import uuid

from fastapi import APIRouter, BackgroundTasks, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select

from app import audit
from app.config import get_settings
from app.deps import Auth, CurrentPatient, DbSession
from app.ml.engine import get_bundle
from app.models import LabMeasurement, Medication, Prediction, Report
from app.schemas import (
    LabOut,
    MedicationOut,
    ReportDetail,
    ReportStatus,
    ReportSummary,
    ReviewIn,
    ReviewResult,
)
from app.services import predictions as pred_svc
from app.services.context import build_context, readiness
from app.services.documents import DocumentError, store_file, stored_path, validate_upload
from app.services.reports import confirm_review, process_report

router = APIRouter(prefix="/reports", tags=["reports"])

_MEDIA = {"pdf": "application/pdf", "png": "image/png", "jpeg": "image/jpeg"}


def owned_report(db: DbSession, patient: CurrentPatient, report_id: uuid.UUID) -> Report:
    report = db.scalar(select(Report).where(Report.id == report_id, Report.patient_id == patient.id))
    if report is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found")
    return report


def _summaries(db: DbSession, reports: list[Report]) -> list[ReportSummary]:
    ids = [r.id for r in reports]
    counts = dict(db.execute(
        select(LabMeasurement.report_id, func.count())
        .where(LabMeasurement.report_id.in_(ids), LabMeasurement.status == "verified")
        .group_by(LabMeasurement.report_id)
    ).tuples().all())
    preds: dict[uuid.UUID, list[Prediction]] = {}
    for p in db.scalars(select(Prediction).where(Prediction.report_id.in_(ids)).order_by(Prediction.created_at)):
        preds.setdefault(p.report_id, []).append(p)  # type: ignore[arg-type]
    out = []
    for r in reports:
        s = ReportSummary.model_validate(r)
        s.measurement_count = counts.get(r.id, 0)
        s.prediction_count = len(preds.get(r.id, []))
        s.latest_prediction_id = preds[r.id][-1].id if r.id in preds else None
        out.append(s)
    return out


@router.post("/upload", response_model=ReportSummary, status_code=status.HTTP_202_ACCEPTED)
async def upload(file: UploadFile, background: BackgroundTasks, auth: Auth, patient: CurrentPatient,
                 db: DbSession) -> ReportSummary:
    limit = get_settings().max_upload_bytes
    data = await file.read(limit + 1)
    filename = (file.filename or "report").replace("/", "_").replace("\\", "_")[:255]
    try:
        file_type = validate_upload(filename, data)
    except DocumentError as exc:
        audit.record(db, "upload_rejected", user_id=auth.user.id, patient_id=patient.id, details={"code": exc.code})
        db.commit()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, {"code": exc.code, "message": exc.message}) from None
    key, digest = store_file(data, file_type)
    report = Report(patient_id=patient.id, uploaded_by=auth.user.id, original_filename=filename, storage_key=key,
                    file_type=file_type, file_size=len(data), sha256=digest, status="uploaded")
    db.add(report)
    db.flush()
    audit.record(db, "report_uploaded", user_id=auth.user.id, patient_id=patient.id, entity_type="report",
                 entity_id=report.id, details={"file_type": file_type, "bytes": len(data)})
    db.commit()
    background.add_task(process_report, report.id)
    return _summaries(db, [report])[0]


@router.get("", response_model=list[ReportSummary])
def list_reports(patient: CurrentPatient, db: DbSession) -> list[ReportSummary]:
    reports = list(db.scalars(select(Report).where(Report.patient_id == patient.id)
                              .order_by(Report.uploaded_at.desc())))
    return _summaries(db, reports)


@router.get("/{report_id}", response_model=ReportDetail)
def get_report(report_id: uuid.UUID, patient: CurrentPatient, db: DbSession) -> ReportDetail:
    report = owned_report(db, patient, report_id)
    base = _summaries(db, [report])[0]
    labs = db.scalars(select(LabMeasurement).where(LabMeasurement.report_id == report.id)
                      .order_by(LabMeasurement.created_at))
    meds = db.scalars(select(Medication).where(Medication.source_report_id == report.id)
                      .order_by(Medication.created_at))
    preds = db.scalars(select(Prediction).where(Prediction.report_id == report.id)
                       .order_by(Prediction.created_at.desc()))
    return ReportDetail(
        **base.model_dump(),
        text_method=report.text_method,
        extraction_model=report.extraction_model,
        draft=report.extraction,
        labs=[LabOut.model_validate(x) for x in labs],
        medications=[MedicationOut.model_validate(x) for x in meds],
        predictions=[pred_svc.summary(p) for p in preds],
    )


@router.get("/{report_id}/status", response_model=ReportStatus)
def report_status(report_id: uuid.UUID, patient: CurrentPatient, db: DbSession) -> ReportStatus:
    r = owned_report(db, patient, report_id)
    return ReportStatus(id=r.id, status=r.status, failure_code=r.failure_code, failure_message=r.failure_message)


@router.get("/{report_id}/file")
def report_file(report_id: uuid.UUID, patient: CurrentPatient, db: DbSession) -> FileResponse:
    r = owned_report(db, patient, report_id)
    return FileResponse(stored_path(r.storage_key), media_type=_MEDIA[r.file_type],
                        filename=r.original_filename, headers={"Cache-Control": "private, no-store"})


@router.post("/{report_id}/retry", response_model=ReportStatus, status_code=status.HTTP_202_ACCEPTED)
def retry(report_id: uuid.UUID, background: BackgroundTasks, auth: Auth, patient: CurrentPatient,
          db: DbSession) -> ReportStatus:
    r = owned_report(db, patient, report_id)
    if r.status != "failed":
        raise HTTPException(status.HTTP_409_CONFLICT, "Only failed reports can be reprocessed")
    r.status = "uploaded"
    audit.record(db, "report_retry", user_id=auth.user.id, patient_id=patient.id, entity_type="report",
                 entity_id=r.id)
    db.commit()
    background.add_task(process_report, r.id)
    return ReportStatus(id=r.id, status=r.status, failure_code=None, failure_message=None)


@router.post("/{report_id}/confirm", response_model=ReviewResult)
def confirm(report_id: uuid.UUID, body: ReviewIn, auth: Auth, patient: CurrentPatient,
            db: DbSession) -> ReviewResult:
    report = owned_report(db, patient, report_id)
    bundle = get_bundle()
    saved, corrections, meds = confirm_review(db, auth.user, patient, report, body, bundle)
    db.commit()
    ctx = build_context(db, patient, bundle)
    return ReviewResult(
        report=ReportStatus(id=report.id, status=report.status, failure_code=None, failure_message=None),
        labs_saved=saved, corrections=corrections, medications_active=len(meds), readiness=readiness(ctx, bundle),
    )
