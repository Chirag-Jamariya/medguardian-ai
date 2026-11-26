from fastapi import APIRouter
from sqlalchemy import select

from app import audit
from app.deps import Auth, CurrentPatient, DbSession
from app.ml import contract as c
from app.models import Allergy, Diagnosis, LabMeasurement
from app.schemas import ChecklistIn, ChecklistItem, ClinicalHistoryOut, LabOut, PatientOut, ProfileUpdate
from app.services.history import apply_checklist

router = APIRouter(prefix="/patient", tags=["patient"])


@router.get("/profile", response_model=PatientOut)
def get_profile(patient: CurrentPatient) -> PatientOut:
    return PatientOut.model_validate(patient)


@router.patch("/profile", response_model=PatientOut)
def update_profile(body: ProfileUpdate, auth: Auth, patient: CurrentPatient, db: DbSession) -> PatientOut:
    changed = body.model_dump(exclude_unset=True, exclude_none=True)
    for field, value in changed.items():
        setattr(patient, field, value)
    audit.record(db, "profile_updated", user_id=auth.user.id, patient_id=patient.id,
                 details={"fields": sorted(changed)})
    db.commit()
    return PatientOut.model_validate(patient)


def _history(db: DbSession, patient: CurrentPatient) -> ClinicalHistoryOut:
    dx = list(db.scalars(select(Diagnosis).where(Diagnosis.patient_id == patient.id, Diagnosis.status == "active")))
    al = list(db.scalars(select(Allergy).where(Allergy.patient_id == patient.id, Allergy.status == "active")))
    dx_sources: dict[str, list[str]] = {}
    for d in dx:
        if d.model_condition:
            dx_sources.setdefault(d.model_condition, []).append(d.source)
    al_sources: dict[str, list[str]] = {}
    for a in al:
        if a.model_allergen:
            al_sources.setdefault(a.model_allergen, []).append(a.source)
    return ClinicalHistoryOut(
        history_confirmed_at=patient.history_confirmed_at,
        conditions=[ChecklistItem(key=k, label=c.CONDITION_LABELS[k], present=k in dx_sources,
                                  sources=sorted(set(dx_sources.get(k, [])))) for k in c.CONDITION_FEATURES],
        allergies=[ChecklistItem(key=k, label=c.ALLERGY_LABELS[k], present=k in al_sources,
                                 sources=sorted(set(al_sources.get(k, [])))) for k in c.ALLERGY_FEATURES],
        other_diagnoses=sorted({d.description for d in dx if not d.model_condition}),
        other_allergies=sorted({a.description for a in al if not a.model_allergen}),
    )


@router.get("/clinical-history", response_model=ClinicalHistoryOut)
def clinical_history(patient: CurrentPatient, db: DbSession) -> ClinicalHistoryOut:
    return _history(db, patient)


@router.put("/clinical-history", response_model=ClinicalHistoryOut)
def confirm_checklist(body: ChecklistIn, auth: Auth, patient: CurrentPatient, db: DbSession) -> ClinicalHistoryOut:
    apply_checklist(db, auth.user.id, patient, body)
    db.commit()
    return _history(db, patient)


@router.get("/labs", response_model=list[LabOut])
def lab_history(patient: CurrentPatient, db: DbSession, model_feature: str | None = None) -> list[LabOut]:
    q = select(LabMeasurement).where(LabMeasurement.patient_id == patient.id, LabMeasurement.status == "verified")
    if model_feature is not None:
        q = q.where(LabMeasurement.model_feature == model_feature)
    rows = db.scalars(q.order_by(LabMeasurement.measured_at, LabMeasurement.created_at))
    return [LabOut.model_validate(r) for r in rows]
