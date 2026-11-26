import hashlib
import io
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.config import get_settings

Image.MAX_IMAGE_PIXELS = 60_000_000

_EXTENSIONS = {".pdf": "pdf", ".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg"}
_MIN_CHARS_PER_PAGE = 40
_MAX_IMAGE_EDGE = 2000


class DocumentError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def sniff_type(data: bytes) -> str | None:
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    return None


def validate_upload(filename: str, data: bytes) -> str:
    settings = get_settings()
    if not data:
        raise DocumentError("empty_file", "The file is empty.")
    if len(data) > settings.max_upload_bytes:
        raise DocumentError(
            "file_too_large", f"The file exceeds the {settings.max_upload_bytes // (1024 * 1024)} MB limit."
        )
    ext_type = _EXTENSIONS.get(Path(filename).suffix.lower())
    if ext_type is None:
        raise DocumentError("unsupported_extension", "Only PDF, PNG and JPEG files are accepted.")
    actual = sniff_type(data)
    if actual is None:
        raise DocumentError("unsupported_content", "The file content is not a PDF, PNG or JPEG.")
    if actual != ext_type:
        raise DocumentError("type_mismatch", f"The file extension says {ext_type} but the content is {actual}.")
    if actual == "pdf":
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise DocumentError("pdf_encrypted", "Password-protected PDFs cannot be processed.")
            pages = len(reader.pages)
        except PdfReadError as exc:
            raise DocumentError("corrupt_file", "The PDF is damaged or unreadable.") from exc
        if pages == 0:
            raise DocumentError("corrupt_file", "The PDF has no pages.")
        if pages > settings.max_pdf_pages:
            raise DocumentError("too_many_pages", f"PDFs are limited to {settings.max_pdf_pages} pages.")
    else:
        try:
            with Image.open(io.BytesIO(data)) as img:
                img.verify()
        except (Image.DecompressionBombError, OSError, SyntaxError) as exc:
            raise DocumentError("corrupt_file", "The image is damaged, unreadable or too large.") from exc
    return actual


def store_file(data: bytes, file_type: str) -> tuple[str, str]:
    upload_dir = get_settings().resolved_upload_dir()
    upload_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    key = f"{uuid.uuid4().hex}.{'jpg' if file_type == 'jpeg' else file_type}"
    path = upload_dir / key
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    return key, hashlib.sha256(data).hexdigest()


def stored_path(storage_key: str) -> Path:
    upload_dir = get_settings().resolved_upload_dir()
    path = (upload_dir / storage_key).resolve()
    if path.parent != upload_dir:
        raise DocumentError("bad_storage_key", "Invalid storage reference.")
    return path


@lru_cache
def ocr_languages() -> frozenset[str]:
    if shutil.which("tesseract") is None:
        return frozenset()
    out = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True, timeout=30)
    return frozenset(line.strip() for line in out.stdout.splitlines()[1:] if line.strip())


def ocr_available() -> bool:
    return get_settings().ocr_lang in ocr_languages() and shutil.which("pdftoppm") is not None


def _require_ocr() -> None:
    lang = get_settings().ocr_lang
    if lang not in ocr_languages():
        raise DocumentError(
            "ocr_unavailable",
            f"This document needs OCR, but Tesseract language data '{lang}' is not installed on the server.",
        )


@dataclass
class OcrPage:
    text: str
    mean_confidence: float | None
    redacted_lines: int
    redacted_image: bytes


def _tesseract_tsv(image_path: Path) -> list[dict[str, str]]:
    settings = get_settings()
    try:
        out = subprocess.run(
            ["tesseract", str(image_path), "stdout", "-l", settings.ocr_lang, "--psm", "6", "tsv"],
            capture_output=True, text=True, timeout=settings.ocr_timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        raise DocumentError("ocr_timeout", "OCR took too long; try a smaller or clearer image.") from exc
    if out.returncode != 0:
        raise DocumentError("ocr_failed", "OCR could not read the document.")
    rows = out.stdout.splitlines()
    header = rows[0].split("\t") if rows else []
    return [dict(zip(header, r.split("\t"), strict=False)) for r in rows[1:]]


def _contains_identifier(line: str) -> bool:
    return bool(_PHI_ANYWHERE.search(line) or _EMAIL.search(line) or any(
        not _DATE_LIKE.search(m.group(0)) for m in _PHONE.finditer(line)))


def ocr_page(image_path: Path) -> OcrPage:
    words = [w for w in _tesseract_tsv(image_path) if w.get("level") == "5" and w.get("text", "").strip()]
    lines: dict[tuple[str, str, str], list[dict[str, str]]] = {}
    for w in words:
        lines.setdefault((w["block_num"], w["par_num"], w["line_num"]), []).append(w)

    confs = [float(w["conf"]) for w in words if float(w.get("conf", -1)) >= 0]
    with Image.open(image_path) as src:
        img = src.convert("RGB")
    draw = ImageDraw.Draw(img)
    text_lines: list[str] = []
    redacted = 0
    for ws in lines.values():
        line = " ".join(w["text"] for w in ws)
        text_lines.append(line)
        if _contains_identifier(line):
            redacted += 1
            y0 = min(int(w["top"]) for w in ws)
            y1 = max(int(w["top"]) + int(w["height"]) for w in ws)
            draw.rectangle([0, max(0, y0 - 6), img.width, min(img.height, y1 + 6)], fill="black")
    img.thumbnail((_MAX_IMAGE_EDGE, _MAX_IMAGE_EDGE))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return OcrPage(
        text="\n".join(text_lines),
        mean_confidence=round(sum(confs) / len(confs), 1) if confs else None,
        redacted_lines=redacted,
        redacted_image=buf.getvalue(),
    )


@dataclass
class ExtractedText:
    text: str
    method: str
    page_images: list[bytes] = field(default_factory=list)
    ocr_confidence: float | None = None
    redacted_lines: int = 0


def _from_pages(pages: list[OcrPage]) -> ExtractedText:
    confs = [p.mean_confidence for p in pages if p.mean_confidence is not None]
    return ExtractedText(
        text="\n\n".join(p.text for p in pages),
        method="ocr",
        page_images=[p.redacted_image for p in pages],
        ocr_confidence=round(sum(confs) / len(confs), 1) if confs else None,
        redacted_lines=sum(p.redacted_lines for p in pages),
    )


def extract_text(path: Path, file_type: str) -> ExtractedText:
    if file_type == "pdf":
        reader = PdfReader(str(path))
        pages = [page.extract_text() or "" for page in reader.pages]
        text = "\n\n".join(pages)
        if len(re.sub(r"\s", "", text)) >= _MIN_CHARS_PER_PAGE * len(pages):
            return ExtractedText(text, "pdf_text")
        _require_ocr()
        with tempfile.TemporaryDirectory() as tmp:
            try:
                subprocess.run(
                    ["pdftoppm", "-r", "300", "-png", str(path), str(Path(tmp) / "page")],
                    check=True, capture_output=True, timeout=get_settings().ocr_timeout_seconds,
                )
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
                raise DocumentError("pdf_render_failed", "The scanned PDF could not be rendered for OCR.") from exc
            result = _from_pages([ocr_page(img) for img in sorted(Path(tmp).glob("page*.png"))])
    else:
        _require_ocr()
        result = _from_pages([ocr_page(path)])
    if len(re.sub(r"\s", "", result.text)) < 20:
        raise DocumentError("no_text", "No readable text was found. Please upload a clearer copy of the report.")
    return result


_PHI_LINE = re.compile(
    r"(?im)^(?P<label>[ \t]*(?:patient\s*name|name|address|phone|mobile|tel(?:ephone)?|e-?mail|mrn|uhid|"
    r"patient\s*id|reg(?:istration)?\.?\s*no|aadhaar|ssn|date\s*of\s*birth|dob)\s*[:\-])[^\n]*"
)
_PHI_ANYWHERE = re.compile(
    r"(?i)\b(?:patient\s*name|name|address|phone|mobile|tel(?:ephone)?|e-?mail|mrn|uhid|patient\s*id|"
    r"reg(?:istration)?\.?\s*no|aadhaar|ssn|date\s*of\s*birth|dob)\s*[:\-]"
)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_PHONE = re.compile(r"(?<![\d.])(?:\+\d{1,3}[\s-]?)?(?:\d[\s-]?){9}\d(?![\d.])")
_DATE_LIKE = re.compile(r"\d{4}-\d{2}-\d{2}|\d{2}-\d{2}-\d{4}")


def _redact_phone(m: re.Match[str]) -> str:
    return m.group(0) if _DATE_LIKE.search(m.group(0)) else "[REDACTED]"


def redact_identifiers(text: str) -> str:
    text = _PHI_LINE.sub(lambda m: f"{m.group('label')} [REDACTED]", text)
    text = _EMAIL.sub("[REDACTED]", text)
    return _PHONE.sub(_redact_phone, text)
