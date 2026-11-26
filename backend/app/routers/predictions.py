import uuid

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app import audit
from app.deps import Auth, CurrentPatient, DbSession
from app.ml.engine import get_bundle
from app.models import Prediction, Report
from app.schemas import (
    CompareIn,
    CompareOut,
    PredictionDetail,
    PredictionSummary,
    PredictRequest,
    Readiness,
    SimulateIn,
    SimulateOut,
)
from app.services import predictions as svc
from app.services.context import build_context, readiness

router = APIRouter(tags=["predictions"])


@router.get("/predictions/readiness", response_model=Readiness)
def get_readiness(patient: CurrentPatient, db: DbSession) -> Readiness:
    bundle = get_bundle()
    return readiness(build_context(db, patient, bundle), bundle)


@router.post("/predict", response_model=PredictionDetail, status_code=status.HTTP_201_CREATED)
def predict(body: PredictRequest, auth: Auth, patient: CurrentPatient, db: DbSession) -> PredictionDetail:
    bundle = get_bundle()
    report = None
    if body.report_id is not None:
        report = db.scalar(select(Report).where(Report.id == body.report_id, Report.patient_id == patient.id))
        if report is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found")
        if report.status != "verified":
            raise HTTPException(status.HTTP_409_CONFLICT, "Confirm the report's values before running a prediction")
    ctx = build_context(db, patient, bundle)
    try:
        prediction = svc.run_prediction(db, auth.user, ctx, bundle, report)
    except HTTPException as exc:
        db.rollback()
        audit.record(db, "prediction_rejected", user_id=auth.user.id, patient_id=patient.id,
                     model_version=bundle.version,
                     details={"issues": [i.code for i in ctx.issues if i.blocking]})
        db.commit()
        raise exc
    db.commit()
    return svc.detail(db, bundle, prediction)


@router.get("/predictions", response_model=list[PredictionSummary])
def list_predictions(patient: CurrentPatient, db: DbSession) -> list[PredictionSummary]:
    rows = db.scalars(select(Prediction).where(Prediction.patient_id == patient.id)
                      .order_by(Prediction.created_at.desc()))
    return [svc.summary(p) for p in rows]


@router.get("/predictions/{prediction_id}", response_model=PredictionDetail)
def get_prediction(prediction_id: uuid.UUID, patient: CurrentPatient, db: DbSession) -> PredictionDetail:
    p = db.scalar(select(Prediction).where(Prediction.id == prediction_id, Prediction.patient_id == patient.id))
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Prediction not found")
    return svc.detail(db, get_bundle(), p)


@router.post("/predictions/simulate", response_model=SimulateOut)
def simulate(body: SimulateIn, auth: Auth, patient: CurrentPatient, db: DbSession) -> SimulateOut:
    bundle = get_bundle()
    ctx = build_context(db, patient, bundle)
    result = svc.simulate(db, bundle, ctx, body)
    audit.record(db, "what_if_simulated", user_id=auth.user.id, patient_id=patient.id, model_version=bundle.version,
                 details={"pairs": len(result.pairs)})
    db.commit()
    return result


@router.post("/predictions/compare-alternatives", response_model=CompareOut)
def compare_alternatives(body: CompareIn, auth: Auth, patient: CurrentPatient, db: DbSession) -> CompareOut:
    bundle = get_bundle()
    result = svc.compare_alternatives(bundle, build_context(db, patient, bundle), body)
    audit.record(db, "alternatives_compared", user_id=auth.user.id, patient_id=patient.id,
                 model_version=bundle.version, details={"candidates": len(result.candidates)})
    db.commit()
    return result
