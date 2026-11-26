import uuid
from dataclasses import dataclass, field
from datetime import date
from itertools import combinations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ml import contract as c
from app.ml.engine import ModelBundle, PatientFeatures
from app.models import Allergy, Diagnosis, LabMeasurement, Medication, Patient
from app.schemas import Issue, LabUsed, Readiness

STALE_AFTER_DAYS = 365


@dataclass
class PatientContext:
    patient: Patient
    features: PatientFeatures
    labs: dict[str, LabMeasurement | None]
    active_medications: list[Medication]
    pairs: list[tuple[Medication, Medication]]
    unscorable: list[dict[str, str]]
    issues: list[Issue] = field(default_factory=list)

    @property
    def ready(self) -> bool:
        return not any(i.blocking for i in self.issues)


def latest_labs(db: Session, patient_id: uuid.UUID) -> dict[str, LabMeasurement | None]:
    out: dict[str, LabMeasurement | None] = {}
    for key in c.LAB_FEATURES:
        out[key] = db.scalar(
            select(LabMeasurement)
            .where(
                LabMeasurement.patient_id == patient_id,
                LabMeasurement.model_feature == key,
                LabMeasurement.status == "verified",
            )
            .order_by(LabMeasurement.measured_at.desc(), LabMeasurement.created_at.desc())
            .limit(1)
        )
    return out


def active_medications(db: Session, patient_id: uuid.UUID) -> list[Medication]:
    return list(
        db.scalars(
            select(Medication)
            .where(Medication.patient_id == patient_id, Medication.end_date.is_(None))
            .order_by(Medication.start_date, Medication.seq)
        )
    )


def present_conditions(db: Session, patient_id: uuid.UUID) -> set[str]:
    return set(
        db.scalars(
            select(Diagnosis.model_condition).where(
                Diagnosis.patient_id == patient_id,
                Diagnosis.status == "active",
                Diagnosis.model_condition.is_not(None),
            )
        )
    )


def present_allergies(db: Session, patient_id: uuid.UUID) -> set[str]:
    return set(
        db.scalars(
            select(Allergy.model_allergen).where(
                Allergy.patient_id == patient_id,
                Allergy.status == "active",
                Allergy.model_allergen.is_not(None),
            )
        )
    )


def build_context(
    db: Session,
    patient: Patient,
    bundle: ModelBundle,
    medications: list[Medication] | None = None,
) -> PatientContext:
    labs = latest_labs(db, patient.id)
    meds = active_medications(db, patient.id) if medications is None else medications
    features = PatientFeatures(
        sex=patient.sex,
        birth_year=patient.birth_date.year,
        labs={k: (m.normalized_value if m is not None else None) for k, m in labs.items()},
        conditions=present_conditions(db, patient.id),
        allergies=present_allergies(db, patient.id),
    )

    issues: list[Issue] = []
    unscorable: list[dict[str, str]] = []
    resolved: list[Medication] = []
    seen_keys: dict[str, Medication] = {}
    for med in meds:
        if med.model_drug_key is None or not bundle.is_known_drug(med.model_drug_key):
            unscorable.append({"medication_id": str(med.id), "name": med.name, "reason": "not_in_model_vocabulary"})
        elif med.model_drug_key in seen_keys:
            unscorable.append({"medication_id": str(med.id), "name": med.name, "reason": "duplicate_of_listed_drug"})
        else:
            seen_keys[med.model_drug_key] = med
            resolved.append(med)
    pairs = list(combinations(resolved, 2))

    if patient.history_confirmed_at is None:
        issues.append(Issue(
            code="history_unconfirmed",
            message="Review your conditions and allergies checklist first. The model treats anything not "
                    "listed as absent, so it must be confirmed.",
            blocking=True,
        ))
    if len(resolved) < 2:
        issues.append(Issue(
            code="too_few_medications",
            message="At least two active medications matched to the model's drug list are needed to assess "
                    "an interaction.",
            blocking=True,
        ))
    for item in unscorable:
        if item["reason"] == "not_in_model_vocabulary":
            issues.append(Issue(
                code="medication_unresolved",
                message=f"'{item['name']}' is not matched to the model's drug list, so pairs with it cannot be scored.",
                blocking=False,
            ))
    today = date.today()
    for key, m in labs.items():
        label = c.LAB_FEATURES[key]["label"]
        if m is None:
            issues.append(Issue(
                code="lab_missing",
                message=f"No verified {label} on file. The model will use its training median and a "
                        "'not tested' flag, as it did during training.",
                blocking=False,
            ))
        elif (today - m.measured_at).days > STALE_AFTER_DAYS:
            issues.append(Issue(
                code="lab_old",
                message=f"Latest {label} is from {m.measured_at.isoformat()}. The model has no staleness "
                        "rule and will use it as the current value.",
                blocking=False,
            ))
    return PatientContext(patient, features, labs, meds, pairs, unscorable, issues)


def lab_used(bundle: ModelBundle, key: str, m: LabMeasurement | None) -> LabUsed:
    spec = c.LAB_FEATURES[key]
    return LabUsed(
        feature=key,
        label=spec["label"],
        unit=spec["unit"],
        value=m.normalized_value if m else None,
        imputed_value=None if m else bundle.lab_medians[key],
        measured_at=m.measured_at if m else None,
        days_old=(date.today() - m.measured_at).days if m else None,
        measurement_id=m.id if m else None,
        report_id=m.report_id if m else None,
        source=m.source if m else None,
    )


def readiness(ctx: PatientContext, bundle: ModelBundle) -> Readiness:
    return Readiness(
        ready=ctx.ready,
        issues=ctx.issues,
        labs=[lab_used(bundle, k, m) for k, m in ctx.labs.items()],
        scorable_medications=len(ctx.active_medications) - len(ctx.unscorable),
        unresolved_medications=[u["name"] for u in ctx.unscorable if u["reason"] == "not_in_model_vocabulary"],
        pair_count=len(ctx.pairs),
    )
