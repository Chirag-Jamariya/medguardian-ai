import os
import re
import zlib
from collections.abc import Iterator
from pathlib import Path

import pytest
from dotenv import dotenv_values

BACKEND = Path(__file__).resolve().parent.parent
_env = {**dotenv_values(BACKEND / ".env"), **os.environ}
TEST_URL = _env.get("TEST_DATABASE_URL")
if not TEST_URL or not re.search(r"/[\w]+_test(\?|$)", TEST_URL):
    raise RuntimeError("TEST_DATABASE_URL must be set and point to a database whose name ends in '_test'")

os.environ["DATABASE_URL"] = TEST_URL
os.environ["COOKIE_SECURE"] = "false"
os.environ["GEMINI_API_KEY"] = ""
os.environ.setdefault("SESSION_SECRET", "test-secret-" + "x" * 40)

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import get_engine  # noqa: E402
from app.services import extraction as extraction_mod  # noqa: E402
from app.services.extraction import ReportExtraction  # noqa: E402

TABLES = [
    "audit_logs", "prediction_pairs", "predictions", "medication_regimen_items", "medication_regimens",
    "medications", "lab_measurements", "diagnoses", "allergies", "reports", "user_sessions", "patients", "users",
]


@pytest.fixture(scope="session", autouse=True)
def _migrated(tmp_path_factory: pytest.TempPathFactory) -> None:
    os.environ["UPLOAD_DIR"] = str(tmp_path_factory.mktemp("uploads"))
    get_settings.cache_clear()
    assert get_settings().database_url == TEST_URL
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.set_main_option("sqlalchemy.url", TEST_URL.replace("%", "%%"))
    command.upgrade(cfg, "head")


@pytest.fixture(autouse=True)
def _clean_db() -> Iterator[None]:
    with get_engine().begin() as conn:
        assert conn.execute(text("SELECT current_database()")).scalar_one().endswith("_test")
        conn.execute(text(f"TRUNCATE {', '.join(TABLES)} RESTART IDENTITY CASCADE"))
    from app.routers import auth

    auth._FAILED.clear()
    yield
    extraction_mod.set_extractor(None)


class FakeExtractor:
    model_name = "fake-gemini"

    def __init__(self, payload: dict | None = None, error: Exception | None = None):
        self.payload = payload
        self.error = error
        self.calls: list[str] = []
        self.images: list[list[bytes] | None] = []

    def extract(self, report_text: str, page_images: list[bytes] | None = None) -> ReportExtraction:
        self.calls.append(report_text)
        self.images.append(page_images)
        if self.error:
            raise self.error
        return ReportExtraction.model_validate(self.payload)


@pytest.fixture
def fake_extractor() -> Iterator[FakeExtractor]:
    fake = FakeExtractor()
    extraction_mod.set_extractor(fake)
    yield fake


def make_text_pdf(lines: list[str]) -> bytes:
    content = "BT /F1 11 Tf 50 780 Td 14 TL " + " ".join(
        "(" + ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") '" for ln in lines
    ) + " ET"
    stream = zlib.compress(content.encode("latin-1"))
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> "
        b"/Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)


SAMPLE_REPORT_LINES = [
    "City Diagnostics - Renal & Liver Panel",
    "Patient Name: Test Person",
    "Phone: 9876543210",
    "Specimen collected: 2026-09-14   Report date: 2026-09-15",
    "Serum Creatinine        1.6    mg/dL     0.7-1.3",
    "eGFR (MDRD)             44     mL/min/1.73m2   >60",
    "ALT (SGPT)              31     U/L       7-56",
    "AST (SGOT)              28     U/L       10-40",
    "HbA1c                   7.4    %         4.0-5.6",
    "Current medication: Warfarin 5 mg once daily",
    "Diagnosis: Chronic kidney disease stage 3; Type 2 diabetes mellitus",
]

SAMPLE_EXTRACTION = {
    "is_medical_report": True,
    "report_date": "2026-09-15",
    "specimen_date": "2026-09-14",
    "labs": [
        {"test_name": "Serum Creatinine", "value": "1.6", "unit": "mg/dL", "reference_range": "0.7-1.3"},
        {"test_name": "eGFR (MDRD)", "value": "44", "unit": "mL/min/1.73m2", "reference_range": ">60",
         "method": "MDRD"},
        {"test_name": "ALT (SGPT)", "value": "31", "unit": "U/L", "reference_range": "7-56"},
        {"test_name": "AST (SGOT)", "value": "28", "unit": "U/L", "reference_range": "10-40"},
        {"test_name": "HbA1c", "value": "7.4", "unit": "%", "reference_range": "4.0-5.6"},
    ],
    "medications": [{"name": "Warfarin", "dose_amount": 5, "dose_unit": "mg", "frequency": "once daily"}],
    "diagnoses": [{"description": "Chronic kidney disease stage 3"}, {"description": "Type 2 diabetes mellitus"}],
    "allergies": [],
    "notes": [],
}
