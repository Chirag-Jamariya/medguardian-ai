import io

import pytest
from PIL import Image

from app.services import labs
from app.services.clinical_terms import suggest_allergen, suggest_condition
from app.services.documents import DocumentError, redact_identifiers, validate_upload
from app.services.extraction import ExtractionError, gemini_schema, grounding_warnings, parse_extraction
from tests.conftest import SAMPLE_EXTRACTION, make_text_pdf


@pytest.mark.parametrize(("name", "specimen", "method", "feature"), [
    ("Serum Creatinine", None, None, "creatinine_serum"),
    ("Creatinine", "Whole blood", None, "creatinine_blood"),
    ("Creatinine clearance", None, None, None),
    ("eGFR", None, "MDRD", "egfr_mdrd"),
    ("eGFR (CKD-EPI 2021)", None, None, None),
    ("SGPT", None, None, "alt"),
    ("Aspartate aminotransferase", None, None, "ast"),
    ("Urine albumin/creatinine ratio", "urine", None, "uacr"),
    ("HbA1c", None, None, None),
])
def test_lab_feature_suggestions(name: str, specimen: str | None, method: str | None, feature: str | None) -> None:
    assert labs.suggest_feature(name, specimen, method).model_feature == feature


def test_unspecified_egfr_formula_is_flagged() -> None:
    s = labs.suggest_feature("eGFR")
    assert s.model_feature == "egfr_mdrd" and "not stated" in (s.note or "")


def test_unit_conversion_and_metadata() -> None:
    n = labs.normalise("creatinine_serum", "141", "µmol/L")
    assert n.normalized_value == pytest.approx(1.5947, abs=1e-4) and n.normalized_unit == "mg/dL"
    assert n.conversion_note and "141" in n.conversion_note
    assert labs.normalise("uacr", "3", "mg/mmol").normalized_value == pytest.approx(26.52)
    assert labs.normalise("alt", "0.5", "ukat/L").normalized_value == pytest.approx(30.0)
    same = labs.normalise("alt", "31", "U/L")
    assert same.normalized_value == 31.0 and same.conversion_note is None


def test_never_silently_substitutes_values() -> None:
    assert labs.normalise("egfr_mdrd", ">60", "mL/min/1.73m2").error
    assert labs.normalise("alt", "", "U/L").error
    assert labs.normalise("creatinine_serum", "1.2", "g/L").error
    assert labs.normalise("egfr_mdrd", "250", "mL/min/1.73m2").warning


def test_condition_and_allergy_suggestions() -> None:
    assert suggest_condition("CKD stage 3b") == "ckd_stage_3"
    assert suggest_condition("Chronic kidney disease stage IV") == "ckd_stage_4"
    assert suggest_condition("Type 2 diabetes mellitus") == "type_2_diabetes"
    assert suggest_condition("Diabetic neuropathy") == "t2dm_neuropathy"
    assert suggest_condition("Asthma") is None
    assert suggest_allergen("Allergic to penicillin") == "penicillin_v"
    assert suggest_allergen("Bactrim rash") == "sulfamethoxazole_trimethoprim"


def test_upload_validation() -> None:
    pdf = make_text_pdf(["hello"])
    assert validate_upload("r.pdf", pdf) == "pdf"
    buf = io.BytesIO()
    Image.new("RGB", (50, 50), "white").save(buf, "PNG")
    assert validate_upload("scan.PNG", buf.getvalue()) == "png"
    cases = [("r.pdf", b"", "empty_file"), ("r.exe", pdf, "unsupported_extension"),
             ("r.png", pdf, "type_mismatch"), ("r.pdf", b"not a pdf at all", "unsupported_content"),
             ("r.pdf", b"%PDF-1.4 garbage", "corrupt_file"), ("r.png", b"\x89PNG\r\n\x1a\nbroken", "corrupt_file"),
             ("r.pdf", b"%PDF-" + b"0" * (11 * 1024 * 1024), "file_too_large")]
    for name, data, code in cases:
        with pytest.raises(DocumentError) as exc:
            validate_upload(name, data)
        assert exc.value.code == code


def test_redaction_keeps_lab_content() -> None:
    text = "Patient Name: Jane Roe\nDOB: 1950-01-01\nPhone: +91 98765 43210\nmail jane@x.org\n" \
           "Collected 2026-09-14 10:30\nSerum Creatinine 1.6 mg/dL"
    out = redact_identifiers(text)
    for secret in ("Jane Roe", "1950-01-01", "98765", "jane@x.org"):
        assert secret not in out
    assert "2026-09-14" in out and "Serum Creatinine 1.6 mg/dL" in out


def test_extraction_schema_is_strict() -> None:
    assert parse_extraction(__import__("json").dumps(SAMPLE_EXTRACTION)).labs[0].value == "1.6"
    for bad in ('{"is_medical_report": true, "labs": [{"test_name": "x"}]}',
                '{"is_medical_report": true, "surprise": 1}',
                '{"is_medical_report": true, "report_date": "2999-01-01"}',
                "not json"):
        with pytest.raises(ExtractionError):
            parse_extraction(bad)


def test_gemini_schema_strips_unsupported_keywords() -> None:
    blob = __import__("json").dumps(gemini_schema())
    assert "maxLength" not in blob and "additionalProperties" not in blob and "maxItems" not in blob
    assert '"labs"' in blob


def test_grounding_flags_values_absent_from_source() -> None:
    ex = parse_extraction(__import__("json").dumps(SAMPLE_EXTRACTION))
    warnings = grounding_warnings(ex, "Serum Creatinine 1.6 mg/dL eGFR 44 ALT 31 AST 28 HbA1c 7.4 Warfarin")
    assert warnings == {"labs": [], "medications": []}
    warnings = grounding_warnings(ex, "Serum Creatinine 9.9")
    assert 0 in warnings["labs"] and 0 in warnings["medications"]


def _scan(tmp_path, fmt: str):  # type: ignore[no-untyped-def]
    from PIL import ImageDraw, ImageFont

    img = Image.new("RGB", (1400, 300), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=48)
    draw.text((40, 60), "Serum Creatinine 1.6 mg/dL", fill="black", font=font)
    draw.text((40, 160), "ALT 31 U/L  AST 28 U/L", fill="black", font=font)
    path = tmp_path / f"scan.{fmt}"
    img.save(path, "PDF" if fmt == "pdf" else "PNG", resolution=150)
    return path


@pytest.mark.parametrize("fmt", ["png", "pdf"])
def test_scanned_documents_use_ocr(tmp_path, fmt: str) -> None:  # type: ignore[no-untyped-def]
    from app.services.documents import extract_text, ocr_available

    path = _scan(tmp_path, fmt)
    if not ocr_available():
        with pytest.raises(DocumentError) as exc:
            extract_text(path, fmt)
        assert exc.value.code == "ocr_unavailable"
    else:
        out = extract_text(path, fmt)
        assert out.method == "ocr" and "creatinine" in out.text.lower()


def test_text_pdf_skips_ocr(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from app.services.documents import extract_text

    path = tmp_path / "t.pdf"
    path.write_bytes(make_text_pdf(["Serum Creatinine 1.6 mg/dL, ALT 31 U/L, AST 28 U/L, eGFR 44"]))
    out = extract_text(path, "pdf")
    assert out.method == "pdf_text" and "Creatinine 1.6" in out.text


def test_gemini_retries_transient_errors_then_falls_back(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import json as _json

    from google.genai import errors

    from app.services import extraction as ext

    monkeypatch.setattr(ext.time, "sleep", lambda _s: None)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "fallback-model")
    ext.get_settings.cache_clear()
    try:
        extractor = ext.GeminiExtractor()
    finally:
        monkeypatch.delenv("GEMINI_API_KEY")
        monkeypatch.delenv("GEMINI_FALLBACK_MODEL")
        ext.get_settings.cache_clear()
    assert extractor._models == ["gemini-3.1-flash-lite", "fallback-model"]
    calls: list[str] = []

    class Resp:
        text = _json.dumps(SAMPLE_EXTRACTION)

    def fake_call(model: str, _text: str, _images: list[bytes]):  # type: ignore[no-untyped-def]
        calls.append(model)
        if model == extractor._models[0]:
            raise errors.ServerError(503, {"error": {"message": "busy", "status": "UNAVAILABLE"}})
        return Resp()

    monkeypatch.setattr(extractor, "_call", fake_call)
    result = extractor.extract("text")
    assert result.labs[0].value == "1.6"
    assert calls == [extractor._models[0]] * 3 + [extractor._models[1]]
    assert extractor.model_name == extractor._models[1]

    def rejected(model: str, _text: str, _images: list[bytes]):  # type: ignore[no-untyped-def]
        raise errors.ClientError(403, {"error": {"message": "bad key", "status": "PERMISSION_DENIED"}})

    monkeypatch.setattr(extractor, "_call", rejected)
    with pytest.raises(ExtractionError) as exc:
        extractor.extract("text")
    assert exc.value.code == "gemini_auth_failed"


def test_ocr_blacks_out_identifier_lines_but_keeps_lab_lines(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from PIL import ImageDraw, ImageFont

    from app.services.documents import ocr_available, ocr_page

    if not ocr_available():
        pytest.skip("Tesseract 'eng' language data not installed")
    img = Image.new("RGB", (1500, 400), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=44)
    draw.text((40, 40), "Patient Name: Ravi Kumar", fill="black", font=font)
    draw.text((40, 150), "Mobile: 9845012345", fill="black", font=font)
    draw.text((40, 260), "Serum Creatinine 1.9 mg/dL", fill="black", font=font)
    path = tmp_path / "id.png"
    img.save(path)

    page = ocr_page(path)
    assert page.redacted_lines == 2
    assert page.mean_confidence is not None and page.mean_confidence > 50
    assert "Creatinine" in page.text
    with Image.open(io.BytesIO(page.redacted_image)) as out:
        gray = out.convert("L")
        scale = out.width / 1500
        name_row = [gray.getpixel((int(x * scale), int(65 * scale))) for x in range(40, 600, 20)]
        lab_row = [gray.getpixel((int(x * scale), int(285 * scale))) for x in range(40, 900, 10)]
    assert max(name_row) < 40
    assert max(lab_row) > 200 and min(lab_row) < 100
