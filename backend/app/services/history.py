import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.ml import contract as c
from app.models import Allergy, Diagnosis, Patient
from app.schemas import ChecklistIn


def apply_checklist(db: Session, user_id: uuid.UUID, patient: Patient, body: ChecklistIn,
                    source_report_id: uuid.UUID | None = None) -> None:
    bad = (set(body.conditions) - set(c.CONDITION_FEATURES)) | (set(body.allergies) - set(c.ALLERGY_FEATURES))
    if bad:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Unknown items: {sorted(bad)}")
    wanted_dx, wanted_al = set(body.conditions), set(body.allergies)
    removed = added = 0
    for d in db.scalars(select(Diagnosis).where(Diagnosis.patient_id == patient.id, Diagnosis.status == "active",
                                                Diagnosis.model_condition.is_not(None))):
        if d.model_condition in wanted_dx:
            wanted_dx.discard(d.model_condition)
        else:
            d.status = "entered_in_error"
            removed += 1
    for a in db.scalars(select(Allergy).where(Allergy.patient_id == patient.id, Allergy.status == "active",
                                              Allergy.model_allergen.is_not(None))):
        if a.model_allergen in wanted_al:
            wanted_al.discard(a.model_allergen)
        else:
            a.status = "entered_in_error"
            removed += 1
    for k in sorted(wanted_dx):
        db.add(Diagnosis(patient_id=patient.id, description=c.CONDITION_LABELS[k], model_condition=k, source="manual",
                         source_report_id=source_report_id))
        added += 1
    for k in sorted(wanted_al):
        db.add(Allergy(patient_id=patient.id, description=c.ALLERGY_LABELS[k], model_allergen=k, source="manual",
                       source_report_id=source_report_id))
        added += 1
    patient.history_confirmed_at = datetime.now(UTC)
    db.flush()
    audit.record(db, "clinical_history_confirmed", user_id=user_id, patient_id=patient.id,
                 details={"added": added, "retracted": removed, "none_apply": body.none_apply,
                          "via_report": source_report_id is not None})
