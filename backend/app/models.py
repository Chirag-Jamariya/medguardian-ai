import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

SOURCES = ("extracted", "corrected", "manual")
SOURCE_CHECK = "source IN ('extracted', 'corrected', 'manual')"


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class TimestampMixin:
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class User(TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (Index("uq_users_email_lower", text("lower(email)"), unique=True),)

    id: Mapped[uuid.UUID] = _pk()
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")

    patient: Mapped[Patient | None] = relationship(back_populates="user", uselist=False)


class UserSession(Base):
    __tablename__ = "user_sessions"

    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    csrf_token: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Patient(TimestampMixin, Base):
    __tablename__ = "patients"
    __table_args__ = (CheckConstraint("sex IN ('M', 'F')", name="ck_patients_sex"),)

    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    display_name: Mapped[str | None] = mapped_column(String(120))
    birth_date: Mapped[date] = mapped_column(Date, nullable=False)
    sex: Mapped[str] = mapped_column(String(1), nullable=False)
    history_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(back_populates="patient")


class Report(TimestampMixin, Base):
    __tablename__ = "reports"
    __table_args__ = (
        CheckConstraint("file_type IN ('pdf', 'png', 'jpeg')", name="ck_reports_file_type"),
        CheckConstraint(
            "status IN ('uploaded', 'processing', 'extracted', 'failed', 'verified')", name="ck_reports_status"
        ),
        Index("ix_reports_patient_uploaded", "patient_id", "uploaded_at"),
    )

    id: Mapped[uuid.UUID] = _pk()
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), nullable=False)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    file_type: Mapped[str] = mapped_column(String(8), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    uploaded_at: Mapped[datetime] = _created()
    report_date: Mapped[date | None] = mapped_column(Date)
    specimen_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="uploaded")
    failure_code: Mapped[str | None] = mapped_column(String(64))
    failure_message: Mapped[str | None] = mapped_column(Text)
    text_method: Mapped[str | None] = mapped_column(String(16))
    extraction: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    extraction_model: Mapped[str | None] = mapped_column(String(64))
    extracted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LabMeasurement(Base):
    __tablename__ = "lab_measurements"
    __table_args__ = (
        CheckConstraint(SOURCE_CHECK, name="ck_labs_source"),
        CheckConstraint("status IN ('verified', 'entered_in_error')", name="ck_labs_status"),
        CheckConstraint(
            "model_feature IS NULL OR normalized_value IS NOT NULL", name="ck_labs_feature_needs_value"
        ),
        Index("ix_labs_patient_feature_date", "patient_id", "model_feature", "measured_at"),
    )

    id: Mapped[uuid.UUID] = _pk()
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), nullable=False)
    report_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reports.id", ondelete="SET NULL"), index=True)
    test_name: Mapped[str] = mapped_column(String(255), nullable=False)
    original_value: Mapped[str] = mapped_column(String(64), nullable=False)
    original_unit: Mapped[str | None] = mapped_column(String(32))
    value_numeric: Mapped[float | None] = mapped_column(Float)
    normalized_value: Mapped[float | None] = mapped_column(Float)
    normalized_unit: Mapped[str | None] = mapped_column(String(32))
    model_feature: Mapped[str | None] = mapped_column(String(32))
    conversion_note: Mapped[str | None] = mapped_column(Text)
    reference_range: Mapped[str | None] = mapped_column(String(64))
    measured_at: Mapped[date] = mapped_column(Date, nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    extracted_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="verified")
    created_at: Mapped[datetime] = _created()


class Medication(Base):
    __tablename__ = "medications"
    __table_args__ = (
        CheckConstraint(SOURCE_CHECK, name="ck_meds_source"),
        CheckConstraint("end_date IS NULL OR end_date >= start_date", name="ck_meds_dates"),
        Index("ix_meds_patient_active", "patient_id", "end_date"),
    )

    id: Mapped[uuid.UUID] = _pk()
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), nullable=False, unique=True)
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    model_drug_key: Mapped[str | None] = mapped_column(String(255))
    dose_amount: Mapped[float | None] = mapped_column(Float)
    dose_unit: Mapped[str | None] = mapped_column(String(32))
    frequency: Mapped[str | None] = mapped_column(String(64))
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date)
    end_reason: Mapped[str | None] = mapped_column(String(32))
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    source_report_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reports.id", ondelete="SET NULL"))
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("medications.id"))
    extracted_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _created()


class MedicationRegimen(Base):
    __tablename__ = "medication_regimens"

    id: Mapped[uuid.UUID] = _pk()
    patient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reason: Mapped[str] = mapped_column(String(32), nullable=False)
    source_report_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reports.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _created()

    items: Mapped[list[MedicationRegimenItem]] = relationship(cascade="all, delete-orphan")


class MedicationRegimenItem(Base):
    __tablename__ = "medication_regimen_items"

    regimen_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("medication_regimens.id", ondelete="CASCADE"), primary_key=True
    )
    medication_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("medications.id"), primary_key=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False)

    medication: Mapped[Medication] = relationship()


class Diagnosis(Base):
    __tablename__ = "diagnoses"
    __table_args__ = (
        CheckConstraint(SOURCE_CHECK, name="ck_dx_source"),
        CheckConstraint("status IN ('active', 'entered_in_error')", name="ck_dx_status"),
    )

    id: Mapped[uuid.UUID] = _pk()
    patient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True
    )
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    model_condition: Mapped[str | None] = mapped_column(String(64))
    diagnosed_on: Mapped[date | None] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    source_report_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reports.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    created_at: Mapped[datetime] = _created()


class Allergy(Base):
    __tablename__ = "allergies"
    __table_args__ = (
        CheckConstraint(SOURCE_CHECK, name="ck_allergy_source"),
        CheckConstraint("status IN ('active', 'entered_in_error')", name="ck_allergy_status"),
    )

    id: Mapped[uuid.UUID] = _pk()
    patient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True
    )
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    model_allergen: Mapped[str | None] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    source_report_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reports.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    created_at: Mapped[datetime] = _created()


class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (Index("ix_predictions_patient_created", "patient_id", "created_at"),)

    id: Mapped[uuid.UUID] = _pk()
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), nullable=False)
    report_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reports.id", ondelete="SET NULL"), index=True)
    regimen_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("medication_regimens.id"), nullable=False)
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    preprocessing_version: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="completed")
    input_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    pairs_scored: Mapped[int] = mapped_column(Integer, nullable=False)
    pairs_unscorable: Mapped[int] = mapped_column(Integer, nullable=False)
    max_calibrated_probability: Mapped[float | None] = mapped_column(Float)
    any_alert: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime] = _created()

    pairs: Mapped[list[PredictionPair]] = relationship(
        cascade="all, delete-orphan", order_by="PredictionPair.position"
    )


class PredictionPair(Base):
    __tablename__ = "prediction_pairs"
    __table_args__ = (UniqueConstraint("prediction_id", "position"),)

    id: Mapped[uuid.UUID] = _pk()
    prediction_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("predictions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    drug_a_medication_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("medications.id"), nullable=False)
    drug_b_medication_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("medications.id"), nullable=False)
    drug_a_key: Mapped[str] = mapped_column(String(255), nullable=False)
    drug_b_key: Mapped[str] = mapped_column(String(255), nullable=False)
    raw_probability: Mapped[float] = mapped_column(Float, nullable=False)
    calibrated_probability: Mapped[float] = mapped_column(Float, nullable=False)
    risk_score: Mapped[float] = mapped_column(Float, nullable=False)
    risk_tier: Mapped[str] = mapped_column(String(16), nullable=False)
    alert: Mapped[bool] = mapped_column(Boolean, nullable=False)
    feature_vector: Mapped[list[float]] = mapped_column(JSONB, nullable=False)
    shap: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_patient_created", "patient_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    patient_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("patients.id", ondelete="SET NULL"))
    event_type: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    entity_type: Mapped[str | None] = mapped_column(String(32))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    model_version: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _created()
