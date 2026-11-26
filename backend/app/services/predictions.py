import uuid
from datetime import UTC, datetime
from itertools import combinations
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.ml import contract as c
from app.ml.engine import ModelBundle, PairResult, PatientFeatures
from app.models import Medication, MedicationRegimen, MedicationRegimenItem, Prediction, PredictionPair, Report, User
from app.schemas import (
    CandidateResult,
    ChangeSummary,
    CompareIn,
    CompareOut,
    PairOut,
    PredictionDetail,
    PredictionSummary,
    ShapContribution,
    SimPair,
    SimulateIn,
    SimulateOut,
)
from app.services.context import PatientContext, lab_used

SNAPSHOT_SCHEMA = 1


def _med_snapshot(m: Medication) -> dict[str, Any]:
    return {
        "medication_id": str(m.id),
        "name": m.name,
        "model_drug_key": m.model_drug_key,
        "dose_amount": m.dose_amount,
        "dose_unit": m.dose_unit,
        "frequency": m.frequency,
        "start_date": m.start_date.isoformat(),
        "source": m.source,
    }


def snapshot_regimen(db: Session, patient_id: uuid.UUID, meds: list[Medication], reason: str,
                     source_report_id: uuid.UUID | None = None) -> MedicationRegimen:
    latest = db.scalar(
        select(MedicationRegimen)
        .where(MedicationRegimen.patient_id == patient_id)
        .order_by(MedicationRegimen.created_at.desc())
        .limit(1)
    )
    ids = [m.id for m in meds]
    if latest is not None and [i.medication_id for i in sorted(latest.items, key=lambda i: i.position)] == ids:
        return latest
    regimen = MedicationRegimen(patient_id=patient_id, reason=reason, source_report_id=source_report_id)
    regimen.items = [MedicationRegimenItem(medication_id=m.id, position=i) for i, m in enumerate(meds)]
    db.add(regimen)
    db.flush()
    return regimen


def _contributions(bundle: ModelBundle, shap: dict[str, Any] | None) -> list[ShapContribution]:
    labels = c.feature_labels()
    if not shap:
        return []
    return [
        ShapContribution(feature=t["feature"], label=labels.get(t["feature"], t["feature"]), value=t["value"],
                         shap=t["shap"])
        for t in shap.get("top", [])
    ]


def _input_snapshot(bundle: ModelBundle, ctx: PatientContext, results: list[PairResult]) -> dict[str, Any]:
    f = ctx.features
    return {
        "schema": SNAPSHOT_SCHEMA,
        "captured_at": datetime.now(UTC).isoformat(),
        "model_version": bundle.version,
        "preprocessing_version": c.PREPROCESSING_VERSION,
        "decision_threshold": bundle.threshold,
        "feature_names": bundle.features,
        "patient": {
            "sex": f.sex,
            "birth_year": f.birth_year,
            "age_feature": c.AGE_REFERENCE_YEAR - f.birth_year,
            "conditions": sorted(f.conditions),
            "allergies": sorted(f.allergies),
            "history_confirmed_at": ctx.patient.history_confirmed_at.isoformat()
            if ctx.patient.history_confirmed_at else None,
        },
        "labs": [lab_used(bundle, k, m).model_dump(mode="json") for k, m in ctx.labs.items()],
        "medications": [_med_snapshot(m) for m in ctx.active_medications],
        "pairing_rule": "active medications ordered by start date; drug A = earlier entry",
        "unscorable": ctx.unscorable,
    }


def run_prediction(db: Session, user: User, ctx: PatientContext, bundle: ModelBundle,
                   report: Report | None) -> Prediction:
    if not ctx.ready:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            {"message": "Prediction requirements are not met", "issues": [i.model_dump() for i in ctx.issues]},
        )
    pairs = [(a.model_drug_key, b.model_drug_key) for a, b in ctx.pairs]
    results = bundle.predict_pairs(ctx.features, pairs)  # type: ignore[arg-type]
    regimen = snapshot_regimen(db, ctx.patient.id, ctx.active_medications, "prediction",
                               report.id if report else None)
    prediction = Prediction(
        patient_id=ctx.patient.id,
        report_id=report.id if report else None,
        regimen_id=regimen.id,
        requested_by=user.id,
        model_version=bundle.version,
        preprocessing_version=c.PREPROCESSING_VERSION,
        status="completed",
        input_snapshot=_input_snapshot(bundle, ctx, results),
        pairs_scored=len(results),
        pairs_unscorable=len(ctx.unscorable),
        max_calibrated_probability=max(r.calibrated_probability for r in results),
        any_alert=any(r.alert for r in results),
    )
    prediction.pairs = [
        PredictionPair(
            position=i,
            drug_a_medication_id=a.id,
            drug_b_medication_id=b.id,
            drug_a_key=r.drug_a,
            drug_b_key=r.drug_b,
            raw_probability=r.raw_probability,
            calibrated_probability=r.calibrated_probability,
            risk_score=r.risk_score,
            risk_tier=r.risk_tier,
            alert=r.alert,
            feature_vector=r.feature_vector,
            shap=r.shap,
        )
        for i, ((a, b), r) in enumerate(zip(ctx.pairs, results, strict=True))
    ]
    db.add(prediction)
    db.flush()
    audit.record(
        db, "prediction_created", user_id=user.id, patient_id=ctx.patient.id, entity_type="prediction",
        entity_id=prediction.id, model_version=bundle.version,
        details={"pairs_scored": len(results), "pairs_unscorable": len(ctx.unscorable),
                 "any_alert": prediction.any_alert},
    )
    return prediction


def summary(p: Prediction) -> PredictionSummary:
    top = max(p.pairs, key=lambda x: x.calibrated_probability, default=None)
    return PredictionSummary(
        id=p.id, created_at=p.created_at, report_id=p.report_id, model_version=p.model_version,
        pairs_scored=p.pairs_scored, pairs_unscorable=p.pairs_unscorable,
        max_calibrated_probability=p.max_calibrated_probability,
        max_risk_score=top.risk_score if top else None, max_risk_tier=top.risk_tier if top else None,
        any_alert=p.any_alert,
    )


def _changes(db: Session, p: Prediction) -> ChangeSummary | None:
    prev = db.scalar(
        select(Prediction)
        .where(Prediction.patient_id == p.patient_id, Prediction.created_at < p.created_at)
        .order_by(Prediction.created_at.desc())
        .limit(1)
    )
    if prev is None:
        return None
    cur_s, prev_s = p.input_snapshot, prev.input_snapshot
    cur_meds = {m["model_drug_key"] or m["name"] for m in cur_s["medications"]}
    prev_meds = {m["model_drug_key"] or m["name"] for m in prev_s["medications"]}
    prev_labs = {lab["feature"]: (lab["value"], lab["measured_at"]) for lab in prev_s["labs"]}
    labs_changed = [
        lab["label"] for lab in cur_s["labs"] if prev_labs.get(lab["feature"]) != (lab["value"], lab["measured_at"])
    ]
    return ChangeSummary(
        previous_prediction_id=prev.id,
        model_version_changed=prev.model_version != p.model_version,
        medications_added=sorted(cur_meds - prev_meds),
        medications_removed=sorted(prev_meds - cur_meds),
        labs_changed=labs_changed,
        patient_history_changed=prev_s["patient"] != cur_s["patient"],
    )


def detail(db: Session, bundle: ModelBundle, p: Prediction) -> PredictionDetail:
    meds = {m["medication_id"]: m for m in p.input_snapshot["medications"]}
    pairs = [
        PairOut(
            position=x.position, drug_a=x.drug_a_key, drug_b=x.drug_b_key,
            drug_a_medication=meds.get(str(x.drug_a_medication_id), {}),
            drug_b_medication=meds.get(str(x.drug_b_medication_id), {}),
            raw_probability=x.raw_probability, calibrated_probability=x.calibrated_probability,
            risk_score=x.risk_score, risk_tier=x.risk_tier, alert=x.alert,
            shap_base_value=(x.shap or {}).get("base_value"),
            top_contributions=_contributions(bundle, x.shap),
        )
        for x in p.pairs
    ]
    return PredictionDetail(
        **summary(p).model_dump(),
        preprocessing_version=p.preprocessing_version,
        regimen_id=p.regimen_id,
        decision_threshold=p.input_snapshot["decision_threshold"],
        pairs=pairs,
        unscorable=p.input_snapshot["unscorable"],
        labs_used=p.input_snapshot["labs"],
        patient_inputs=p.input_snapshot["patient"],
        changes=_changes(db, p),
    )


def simulate(db: Session, bundle: ModelBundle, ctx: PatientContext, body: SimulateIn) -> SimulateOut:
    keys: list[str] = []
    for k in body.medication_keys:
        if not bundle.is_known_drug(k):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"'{k}' is not in the model's drug list")
        if k not in keys:
            keys.append(k)
    if len(keys) < 2:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Choose at least two different drugs")
    unknown_labs = set(body.lab_overrides) - set(c.LAB_FEATURES)
    if unknown_labs:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Unknown lab features: {sorted(unknown_labs)}")

    base = ctx.features
    features = PatientFeatures(
        sex=base.sex, birth_year=base.birth_year,
        labs={**base.labs, **body.lab_overrides}, conditions=base.conditions, allergies=base.allergies,
    )
    results = bundle.predict_pairs(features, list(combinations(keys, 2)))
    baseline_pairs = [(a.model_drug_key, b.model_drug_key) for a, b in ctx.pairs]
    baseline = {(r.drug_a, r.drug_b): r for r in bundle.predict_pairs(base, baseline_pairs)}  # type: ignore[arg-type]

    out = []
    for r in results:
        b = baseline.get((r.drug_a, r.drug_b))
        out.append(SimPair(
            drug_a=r.drug_a, drug_b=r.drug_b, calibrated_probability=r.calibrated_probability,
            risk_score=r.risk_score, risk_tier=r.risk_tier, alert=r.alert,
            baseline_risk_score=b.risk_score if b else None,
            delta_risk_score=round(r.risk_score - b.risk_score, 1) if b else None,
            top_contributions=_contributions(bundle, r.shap)[:5],
        ))
    max_score = max(r.risk_score for r in results)
    base_max = max((r.risk_score for r in baseline.values()), default=None)
    notes = [
        "Doses are not model inputs, so changing a dose does not change these scores.",
    ]
    if any(k in body.lab_overrides for k in c.LAB_FEATURES):
        notes.append("Lab values were overridden for this simulation only.")
    return SimulateOut(
        model_version=bundle.version, pairs=out, max_risk_score=max_score, baseline_max_risk_score=base_max,
        delta_max_risk_score=round(max_score - base_max, 1) if base_max is not None else None, notes=notes,
    )


def compare_alternatives(bundle: ModelBundle, ctx: PatientContext, body: CompareIn) -> CompareOut:
    regimen: list[str] = list(dict.fromkeys(
        m.model_drug_key for m in ctx.active_medications if m.model_drug_key and bundle.is_known_drug(m.model_drug_key)
    ))
    if body.replace_key not in regimen:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "That medicine is not on your current matched list")
    if len(regimen) < 2:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "At least two matched medicines are needed")
    seen: list[str] = []
    for k in body.candidate_keys:
        if not bundle.is_known_drug(k):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"'{k}' is not in the model's drug list")
        if k == body.replace_key or k in regimen:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"'{k}' is already on your list")
        if k not in seen:
            seen.append(k)

    def score(keys: list[str]) -> list[SimPair]:
        return [
            SimPair(drug_a=r.drug_a, drug_b=r.drug_b, calibrated_probability=r.calibrated_probability,
                    risk_score=r.risk_score, risk_tier=r.risk_tier, alert=r.alert, baseline_risk_score=None,
                    delta_risk_score=None, top_contributions=_contributions(bundle, r.shap)[:3])
            for r in bundle.predict_pairs(ctx.features, list(combinations(keys, 2)))
        ]

    current = score(regimen)
    current_max = max(p.risk_score for p in current)
    results = []
    for cand in seen:
        pairs = score([cand if k == body.replace_key else k for k in regimen])
        top = max(pairs, key=lambda p: p.calibrated_probability)
        results.append(CandidateResult(
            candidate=cand, max_risk_score=top.risk_score, max_risk_tier=top.risk_tier,
            any_alert=any(p.alert for p in pairs), delta_vs_current=round(top.risk_score - current_max, 1),
            pairs=pairs,
        ))
    return CompareOut(
        model_version=bundle.version, replaced=body.replace_key, regimen=regimen, current_max_risk_score=current_max,
        current_pairs=current, candidates=results,
        notes=[
            "Doses are not model inputs: these scores are the same at any dose.",
        ],
    )
