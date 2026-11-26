import uuid
from datetime import date

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from app import audit
from app.deps import Auth, CurrentPatient, DbSession
from app.ml.engine import get_bundle
from app.models import Medication, MedicationRegimen
from app.schemas import DiscontinueIn, DrugResolution, MedicationIn, MedicationOut, RegimenOut
from app.services.context import active_medications
from app.services.predictions import snapshot_regimen

router = APIRouter(prefix="/medications", tags=["medications"])


def _owned(db: DbSession, patient: CurrentPatient, med_id: uuid.UUID) -> Medication:
    med = db.scalar(select(Medication).where(Medication.id == med_id, Medication.patient_id == patient.id))
    if med is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Medication not found")
    return med


def _check_key(key: str | None) -> None:
    if key is not None and not get_bundle().is_known_drug(key):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown model drug match")


def _snapshot(db: DbSession, patient: CurrentPatient) -> None:
    db.flush()
    snapshot_regimen(db, patient.id, active_medications(db, patient.id), "medication_update")


@router.get("", response_model=list[MedicationOut])
def list_medications(patient: CurrentPatient, db: DbSession, include_history: bool = False) -> list[MedicationOut]:
    q = select(Medication).where(Medication.patient_id == patient.id)
    if not include_history:
        q = q.where(Medication.end_date.is_(None))
    rows = db.scalars(q.order_by(Medication.end_date.is_not(None), Medication.start_date.desc(),
                                 Medication.created_at.desc()))
    return [MedicationOut.model_validate(m) for m in rows]


@router.get("/resolve", response_model=DrugResolution)
def resolve(_: CurrentPatient, name: str = Query(min_length=1, max_length=255)) -> DrugResolution:
    resolved, candidates = get_bundle().resolve_drug(name)
    return DrugResolution(query=name, resolved=resolved, candidates=candidates)


@router.get("/vocabulary", response_model=list[str])
def vocabulary(_: CurrentPatient, q: str = Query(default="", max_length=100)) -> list[str]:
    needle = q.strip().lower()
    return [k for k in get_bundle().vocabulary if needle in k][:50]


@router.get("/regimens", response_model=list[RegimenOut])
def regimens(patient: CurrentPatient, db: DbSession) -> list[RegimenOut]:
    rows = db.scalars(select(MedicationRegimen).where(MedicationRegimen.patient_id == patient.id)
                      .order_by(MedicationRegimen.created_at.desc()).limit(50))
    return [
        RegimenOut(id=r.id, reason=r.reason, created_at=r.created_at, source_report_id=r.source_report_id,
                   medications=[MedicationOut.model_validate(i.medication)
                                for i in sorted(r.items, key=lambda i: i.position)])
        for r in rows
    ]


@router.post("", response_model=MedicationOut, status_code=status.HTTP_201_CREATED)
def add_medication(body: MedicationIn, auth: Auth, patient: CurrentPatient, db: DbSession) -> MedicationOut:
    _check_key(body.model_drug_key)
    med = Medication(patient_id=patient.id, **body.model_dump(exclude={"start_date"}),
                     start_date=body.start_date or date.today(), source="manual")
    db.add(med)
    _snapshot(db, patient)
    audit.record(db, "medication_added", user_id=auth.user.id, patient_id=patient.id, entity_type="medication",
                 entity_id=med.id)
    db.commit()
    return MedicationOut.model_validate(med)


@router.patch("/{med_id}", response_model=MedicationOut)
def correct_medication(med_id: uuid.UUID, body: MedicationIn, auth: Auth, patient: CurrentPatient,
                       db: DbSession) -> MedicationOut:
    old = _owned(db, patient, med_id)
    if old.end_date is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only active medications can be corrected")
    _check_key(body.model_drug_key)
    new = Medication(patient_id=patient.id, **body.model_dump(exclude={"start_date"}),
                     start_date=body.start_date or old.start_date, source="corrected", supersedes_id=old.id,
                     source_report_id=old.source_report_id)
    old.end_date = max(date.today(), old.start_date)
    old.end_reason = "corrected"
    db.add(new)
    _snapshot(db, patient)
    audit.record(db, "medication_corrected", user_id=auth.user.id, patient_id=patient.id,
                 entity_type="medication", entity_id=new.id, details={"supersedes": str(old.id)})
    db.commit()
    return MedicationOut.model_validate(new)


@router.post("/{med_id}/discontinue", response_model=MedicationOut)
def discontinue(med_id: uuid.UUID, body: DiscontinueIn, auth: Auth, patient: CurrentPatient,
                db: DbSession) -> MedicationOut:
    med = _owned(db, patient, med_id)
    if med.end_date is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Medication is already inactive")
    end = body.end_date or date.today()
    if end < med.start_date:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "End date is before the start date")
    med.end_date = end
    med.end_reason = body.reason
    _snapshot(db, patient)
    audit.record(db, "medication_discontinued", user_id=auth.user.id, patient_id=patient.id,
                 entity_type="medication", entity_id=med.id, details={"reason": body.reason})
    db.commit()
    return MedicationOut.model_validate(med)
