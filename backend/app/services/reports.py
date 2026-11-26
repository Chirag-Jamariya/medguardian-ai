import logging
import uuid
from datetime import UTC, date, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.config import get_settings
from app.db import get_sessionmaker
from app.ml import contract as c
from app.ml.engine import ModelBundle, get_bundle
from app.models import Allergy, Diagnosis, LabMeasurement, Medication, Patient, Report, User
from app.schemas import ReviewIn, ReviewMedication
from app.services import labs as lab_svc
from app.services.clinical_terms import suggest_allergen, suggest_condition
from app.services.context import active_medications
from app.services.documents import DocumentError, extract_text, redact_identifiers, stored_path
from app.services.extraction import ExtractionError, ReportExtraction, get_extractor, grounding_warnings
from app.services.history import apply_checklist
from app.services.predictions import snapshot_regimen

log = logging.getLogger(__name__)


def build_draft(extraction: ReportExtraction, text: str, method: str, bundle: ModelBundle,
                ocr: dict[str, Any] | None = None) -> dict[str, Any]:
    ungrounded = grounding_warnings(extraction, text)
    labs = []
    for i, lab in enumerate(extraction.labs):
        sug = lab_svc.suggest_feature(lab.test_name, lab.specimen, lab.method)
        norm = lab_svc.normalise(sug.model_feature, lab.value, lab.unit)
        labs.append({
            "index": i, **lab.model_dump(),
            "suggested_feature": sug.model_feature, "suggestion_note": sug.note,
            "normalized_preview": {
                "value": norm.normalized_value, "unit": norm.normalized_unit, "note": norm.conversion_note,
                "error": norm.error, "warning": norm.warning,
            },
            "found_in_source": i not in ungrounded["labs"],
        })
    meds = []
    for i, med in enumerate(extraction.medications):
        resolved, candidates = bundle.resolve_drug(med.name)
        meds.append({
            "index": i, **med.model_dump(), "resolved_key": resolved, "candidates": candidates,
            "found_in_source": i not in ungrounded["medications"],
        })
    return {
        "text_method": method,
        "ocr": None if ocr is None else {**ocr, "corrections": [c.model_dump() for c in extraction.ocr_corrections]},
        "is_medical_report": extraction.is_medical_report,
        "report_date": extraction.report_date,
        "specimen_date": extraction.specimen_date,
        "notes": extraction.notes,
        "labs": labs,
        "medications": meds,
        "diagnoses": [
            {"index": i, "description": d.description, "suggested_key": suggest_condition(d.description)}
            for i, d in enumerate(extraction.diagnoses)
        ],
        "allergies": [
            {"index": i, "description": a.description, "suggested_key": suggest_allergen(a.description)}
            for i, a in enumerate(extraction.allergies)
        ],
    }


def _fail(db: Session, report: Report, code: str, message: str) -> None:
    report.status = "failed"
    report.failure_code = code
    report.failure_message = message
    audit.record(db, "report_processing_failed", patient_id=report.patient_id, entity_type="report",
                 entity_id=report.id, details={"code": code})
    db.commit()


def process_report(report_id: uuid.UUID) -> None:
    with get_sessionmaker()() as db:
        report = db.get(Report, report_id)
        if report is None:
            return
        report.status = "processing"
        report.failure_code = report.failure_message = None
        db.commit()
        try:
            extracted = extract_text(stored_path(report.storage_key), report.file_type)
            report.text_method = extracted.method
            extractor = get_extractor()
            verify = extracted.method == "ocr" and get_settings().gemini_verify_ocr_with_images
            result = extractor.extract(redact_identifiers(extracted.text), extracted.page_images if verify else None)
            if not result.is_medical_report:
                _fail(db, report, "not_medical_report",
                      "This document does not look like a medical or laboratory report. You can still enter "
                      "values manually.")
                return
            ocr = None
            if extracted.method == "ocr":
                ocr = {"engine": "tesseract", "mean_confidence": extracted.ocr_confidence,
                       "redacted_lines": extracted.redacted_lines, "verified_with_images": verify,
                       "pages": len(extracted.page_images)}
            report.extraction = build_draft(result, extracted.text, extracted.method, get_bundle(), ocr)
            report.extraction_model = extractor.model_name
            report.extracted_at = datetime.now(UTC)
            report.status = "extracted"
            audit.record(db, "report_extracted", patient_id=report.patient_id, entity_type="report",
                         entity_id=report.id,
                         details={"text_method": extracted.method, "labs": len(result.labs),
                                  "ocr_corrections": len(result.ocr_corrections), "ocr_verified": verify,
                                  "medications": len(result.medications), "model": extractor.model_name})
            db.commit()
        except (DocumentError, ExtractionError) as exc:
            db.rollback()
            _fail(db, report, exc.code, exc.message)
        except Exception:
            log.exception("Unexpected failure processing report %s", report_id)
            db.rollback()
            _fail(db, report, "internal_error", "Processing failed unexpectedly. Please try again.")


def _err(errors: list[dict[str, Any]]) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, {"message": "Please fix the highlighted items",
                                                               "errors": errors})


def _extracted(draft: dict[str, Any] | None, section: str, index: int | None) -> dict[str, Any] | None:
    if draft is None or index is None:
        return None
    items = draft.get(section, [])
    return items[index] if 0 <= index < len(items) else None


def _source(original: dict[str, Any] | None, submitted: dict[str, Any], fields: tuple[str, ...]) -> str:
    if original is None:
        return "manual"
    return "extracted" if all(original.get(f) == submitted.get(f) for f in fields) else "corrected"


_MED_FIELDS = ("name", "dose_amount", "dose_unit", "frequency")
_LAB_FIELDS = ("test_name", "value", "unit", "reference_range")


def _same_med(m: Medication, s: ReviewMedication) -> bool:
    return (m.name, m.model_drug_key, m.dose_amount, m.dose_unit, m.frequency) == (
        s.name, s.model_drug_key, s.dose_amount, s.dose_unit, s.frequency)


def reconcile_medications(db: Session, patient: Patient, submitted: list[ReviewMedication], bundle: ModelBundle,
                          draft: dict[str, Any] | None, report: Report | None, default_start: date
                          ) -> tuple[list[Medication], int, list[dict[str, Any]]]:
    errors: list[dict[str, Any]] = []
    active = {m.id: m for m in active_medications(db, patient.id)}
    today = date.today()
    corrections = 0
    for i, s in enumerate(submitted):
        if s.model_drug_key is not None and not bundle.is_known_drug(s.model_drug_key):
            errors.append({"section": "medications", "index": i, "message": "Unknown model drug match"})
        if s.existing_medication_id is not None and s.existing_medication_id not in active:
            errors.append({"section": "medications", "index": i, "message": "Medication is not on your active list"})
    if errors:
        return [], 0, errors

    kept: set[uuid.UUID] = set()
    for s in submitted:
        existing = active.get(s.existing_medication_id) if s.existing_medication_id else None
        if existing is not None and _same_med(existing, s):
            kept.add(existing.id)
            continue
        original = _extracted(draft, "medications", s.extracted_index)
        source = "corrected" if existing is not None else _source(original, s.model_dump(), _MED_FIELDS)
        new = Medication(
            patient_id=patient.id, name=s.name, model_drug_key=s.model_drug_key, dose_amount=s.dose_amount,
            dose_unit=s.dose_unit, frequency=s.frequency,
            start_date=existing.start_date if existing else (s.start_date or default_start),
            source=source, source_report_id=report.id if report and original else None,
            supersedes_id=existing.id if existing else None,
            extracted_snapshot={k: original.get(k) for k in _MED_FIELDS} if original and source == "corrected" else None,
        )
        if existing is not None:
            existing.end_date = today
            existing.end_reason = "corrected"
            kept.add(existing.id)
            corrections += 1
        elif source == "corrected":
            corrections += 1
        db.add(new)
    for mid, m in active.items():
        if mid not in kept:
            m.end_date = max(today, m.start_date)
            m.end_reason = "discontinued"
    db.flush()
    return active_medications(db, patient.id), corrections, []


def confirm_review(db: Session, user: User, patient: Patient, report: Report, body: ReviewIn,
                   bundle: ModelBundle) -> tuple[int, int, list[Medication]]:
    if report.status not in ("extracted", "failed"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Report is '{report.status}' and cannot be confirmed now")
    draft = report.extraction
    errors: list[dict[str, Any]] = []
    default_date = body.specimen_date or body.report_date

    seen_features: dict[str, int] = {}
    new_labs: list[LabMeasurement] = []
    corrections = 0
    for i, lab in enumerate(body.labs):
        if lab.model_feature is not None and lab.model_feature not in c.LAB_FEATURES:
            errors.append({"section": "labs", "index": i, "message": "Unknown model feature"})
            continue
        measured_at = lab.measured_at or default_date
        if measured_at is None:
            errors.append({"section": "labs", "index": i,
                           "message": "Enter the date this test was taken (or the report/specimen date)."})
            continue
        if lab.model_feature:
            if lab.model_feature in seen_features:
                errors.append({"section": "labs", "index": i,
                               "message": f"Another test in this report is already mapped to "
                                          f"{c.LAB_FEATURES[lab.model_feature]['label']}."})
                continue
            seen_features[lab.model_feature] = i
        norm = lab_svc.normalise(lab.model_feature, lab.value, lab.unit)
        if norm.error:
            errors.append({"section": "labs", "index": i, "message": norm.error})
            continue
        original = _extracted(draft, "labs", lab.extracted_index)
        source = _source(original, lab.model_dump(), _LAB_FIELDS)
        corrections += source == "corrected"
        new_labs.append(LabMeasurement(
            patient_id=patient.id, report_id=report.id, test_name=lab.test_name, original_value=lab.value,
            original_unit=lab.unit, value_numeric=norm.value_numeric, normalized_value=norm.normalized_value,
            normalized_unit=norm.normalized_unit, model_feature=lab.model_feature,
            conversion_note=norm.conversion_note, reference_range=lab.reference_range, measured_at=measured_at,
            source=source, status="verified",
            extracted_snapshot={k: original.get(k) for k in _LAB_FIELDS} if original and source == "corrected" else None,
        ))
    for section, items, valid in (("diagnoses", body.diagnoses, c.CONDITION_FEATURES),
                                  ("allergies", body.allergies, c.ALLERGY_FEATURES)):
        for i, f in enumerate(items):
            if f.model_key is not None and f.model_key not in valid:
                errors.append({"section": section, "index": i, "message": "Unknown model category"})

    meds, med_corrections, med_errors = reconcile_medications(
        db, patient, body.medications, bundle, draft, report, default_date or date.today())
    errors += med_errors
    if errors:
        db.rollback()
        raise _err(errors)
    corrections += med_corrections
    db.add_all(new_labs)

    existing_dx = {d.model_condition for d in db.scalars(select(Diagnosis).where(
        Diagnosis.patient_id == patient.id, Diagnosis.status == "active"))}
    for f in body.diagnoses:
        if f.model_key is None or f.model_key not in existing_dx:
            original = _extracted(draft, "diagnoses", f.extracted_index)
            db.add(Diagnosis(patient_id=patient.id, description=f.description, model_condition=f.model_key,
                             diagnosed_on=default_date, source=_source(original, f.model_dump(), ("description",)),
                             source_report_id=report.id))
            existing_dx.add(f.model_key)
    existing_al = {a.model_allergen for a in db.scalars(select(Allergy).where(
        Allergy.patient_id == patient.id, Allergy.status == "active"))}
    for f in body.allergies:
        if f.model_key is None or f.model_key not in existing_al:
            original = _extracted(draft, "allergies", f.extracted_index)
            db.add(Allergy(patient_id=patient.id, description=f.description, model_allergen=f.model_key,
                           source=_source(original, f.model_dump(), ("description",)), source_report_id=report.id))
            existing_al.add(f.model_key)

    if body.checklist is not None:
        db.flush()
        apply_checklist(db, user.id, patient, body.checklist, report.id)

    report.report_date = body.report_date
    report.specimen_date = body.specimen_date
    report.status = "verified"
    report.verified_at = datetime.now(UTC)
    report.failure_code = report.failure_message = None
    snapshot_regimen(db, patient.id, meds, "report_confirmation", report.id)
    audit.record(db, "report_verified", user_id=user.id, patient_id=patient.id, entity_type="report",
                 entity_id=report.id,
                 details={"labs": len(new_labs), "corrections": corrections, "active_medications": len(meds)})
    return len(new_labs), corrections, meds
