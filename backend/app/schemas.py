import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

Sex = Literal["M", "F"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
OptShort = Annotated[str, StringConstraints(strip_whitespace=True, max_length=64)] | None


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def _not_future(v: date) -> date:
    if v > date.today():
        raise ValueError("date cannot be in the future")
    return v


PastDate = Annotated[date, AfterValidator(_not_future)]


class RegisterIn(BaseModel):
    email: EmailStr
    password: Annotated[str, StringConstraints(min_length=10, max_length=128)]
    display_name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None
    birth_date: date
    sex: Sex

    @field_validator("birth_date")
    @classmethod
    def _birth(cls, v: date) -> date:
        if v > date.today() or v.year < 1900:
            raise ValueError("birth date is out of range")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: Annotated[str, StringConstraints(max_length=128)]


class DeactivateIn(BaseModel):
    password: Annotated[str, StringConstraints(max_length=128)]


class UserOut(ORM):
    id: uuid.UUID
    email: str
    is_active: bool
    created_at: datetime


class PatientOut(ORM):
    id: uuid.UUID
    display_name: str | None
    birth_date: date
    sex: Sex
    history_confirmed_at: datetime | None


class MeOut(BaseModel):
    user: UserOut
    patient: PatientOut | None


class ProfileUpdate(BaseModel):
    display_name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None
    birth_date: PastDate | None = None
    sex: Sex | None = None


class ChecklistItem(BaseModel):
    key: str
    label: str
    present: bool
    sources: list[str]


class ClinicalHistoryOut(BaseModel):
    history_confirmed_at: datetime | None
    conditions: list[ChecklistItem]
    allergies: list[ChecklistItem]
    other_diagnoses: list[str]
    other_allergies: list[str]


class ChecklistIn(BaseModel):
    conditions: list[str] = Field(max_length=50)
    allergies: list[str] = Field(max_length=50)
    none_apply: bool = False

    @model_validator(mode="after")
    def _explicit_none(self) -> ChecklistIn:
        if not self.conditions and not self.allergies and not self.none_apply:
            raise ValueError("Tick the conditions and allergies that apply, or confirm that none of them apply")
        if self.none_apply and (self.conditions or self.allergies):
            raise ValueError("'None apply' cannot be combined with ticked items")
        return self


class LabOut(ORM):
    id: uuid.UUID
    report_id: uuid.UUID | None
    test_name: str
    original_value: str
    original_unit: str | None
    normalized_value: float | None
    normalized_unit: str | None
    model_feature: str | None
    conversion_note: str | None
    reference_range: str | None
    measured_at: date
    source: str
    status: str
    created_at: datetime


class MedicationOut(ORM):
    id: uuid.UUID
    name: str
    model_drug_key: str | None
    dose_amount: float | None
    dose_unit: str | None
    frequency: str | None
    start_date: date
    end_date: date | None
    end_reason: str | None
    source: str
    source_report_id: uuid.UUID | None
    supersedes_id: uuid.UUID | None
    created_at: datetime


class MedicationIn(BaseModel):
    name: Name
    model_drug_key: str | None = None
    dose_amount: float | None = Field(default=None, ge=0, le=100000)
    dose_unit: OptShort = None
    frequency: OptShort = None
    start_date: PastDate | None = None


class DiscontinueIn(BaseModel):
    end_date: PastDate | None = None
    reason: Literal["discontinued", "entered_in_error"] = "discontinued"


class DrugResolution(BaseModel):
    query: str
    resolved: str | None
    candidates: list[str]


class RegimenOut(BaseModel):
    id: uuid.UUID
    reason: str
    created_at: datetime
    source_report_id: uuid.UUID | None
    medications: list[MedicationOut]


class ReportSummary(ORM):
    id: uuid.UUID
    original_filename: str
    file_type: str
    file_size: int
    uploaded_at: datetime
    report_date: date | None
    specimen_date: date | None
    status: str
    failure_code: str | None
    failure_message: str | None
    measurement_count: int = 0
    prediction_count: int = 0
    latest_prediction_id: uuid.UUID | None = None


class ReportStatus(BaseModel):
    id: uuid.UUID
    status: str
    failure_code: str | None
    failure_message: str | None


class ReportDetail(ReportSummary):
    text_method: str | None
    extraction_model: str | None
    draft: dict[str, Any] | None
    labs: list[LabOut]
    medications: list[MedicationOut]
    predictions: list[PredictionSummary]


class ReviewLab(BaseModel):
    extracted_index: int | None = None
    test_name: Name
    value: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    unit: OptShort = None
    reference_range: OptShort = None
    measured_at: PastDate | None = None
    model_feature: str | None = None


class ReviewMedication(MedicationIn):
    existing_medication_id: uuid.UUID | None = None
    extracted_index: int | None = None


class ReviewFinding(BaseModel):
    extracted_index: int | None = None
    description: Name
    model_key: str | None = None


class ReviewIn(BaseModel):
    report_date: PastDate | None = None
    specimen_date: PastDate | None = None
    labs: list[ReviewLab] = Field(default_factory=list, max_length=200)
    medications: list[ReviewMedication] = Field(default_factory=list, max_length=100)
    diagnoses: list[ReviewFinding] = Field(default_factory=list, max_length=100)
    allergies: list[ReviewFinding] = Field(default_factory=list, max_length=100)
    checklist: ChecklistIn | None = None


class ReviewResult(BaseModel):
    report: ReportStatus
    labs_saved: int
    corrections: int
    medications_active: int
    readiness: Readiness


class Issue(BaseModel):
    code: str
    message: str
    blocking: bool


class LabUsed(BaseModel):
    feature: str
    label: str
    unit: str
    value: float | None
    imputed_value: float | None
    measured_at: date | None
    days_old: int | None
    measurement_id: uuid.UUID | None
    report_id: uuid.UUID | None
    source: str | None


class Readiness(BaseModel):
    ready: bool
    issues: list[Issue]
    labs: list[LabUsed]
    scorable_medications: int
    unresolved_medications: list[str]
    pair_count: int


class PredictRequest(BaseModel):
    report_id: uuid.UUID | None = None


class ShapContribution(BaseModel):
    feature: str
    label: str
    value: float
    shap: float


class PairOut(BaseModel):
    position: int
    drug_a: str
    drug_b: str
    drug_a_medication: dict[str, Any]
    drug_b_medication: dict[str, Any]
    raw_probability: float
    calibrated_probability: float
    risk_score: float
    risk_tier: str
    alert: bool
    shap_base_value: float | None
    top_contributions: list[ShapContribution]


class PredictionSummary(BaseModel):
    id: uuid.UUID
    created_at: datetime
    report_id: uuid.UUID | None
    model_version: str
    pairs_scored: int
    pairs_unscorable: int
    max_calibrated_probability: float | None
    max_risk_score: float | None
    max_risk_tier: str | None
    any_alert: bool


class ChangeSummary(BaseModel):
    previous_prediction_id: uuid.UUID
    model_version_changed: bool
    medications_added: list[str]
    medications_removed: list[str]
    labs_changed: list[str]
    patient_history_changed: bool


class PredictionDetail(PredictionSummary):
    preprocessing_version: str
    regimen_id: uuid.UUID
    decision_threshold: float
    pairs: list[PairOut]
    unscorable: list[dict[str, Any]]
    labs_used: list[dict[str, Any]]
    patient_inputs: dict[str, Any]
    changes: ChangeSummary | None


class SimulateIn(BaseModel):
    medication_keys: list[str] = Field(min_length=2, max_length=30)
    lab_overrides: dict[str, float | None] = Field(default_factory=dict)


class SimPair(BaseModel):
    drug_a: str
    drug_b: str
    calibrated_probability: float
    risk_score: float
    risk_tier: str
    alert: bool
    baseline_risk_score: float | None
    delta_risk_score: float | None
    top_contributions: list[ShapContribution]


class SimulateOut(BaseModel):
    model_version: str
    pairs: list[SimPair]
    max_risk_score: float | None
    baseline_max_risk_score: float | None
    delta_max_risk_score: float | None
    notes: list[str]


class CompareIn(BaseModel):
    replace_key: str
    candidate_keys: list[str] = Field(min_length=1, max_length=8)


class CandidateResult(BaseModel):
    candidate: str
    max_risk_score: float
    max_risk_tier: str
    any_alert: bool
    delta_vs_current: float
    pairs: list[SimPair]


class CompareOut(BaseModel):
    model_version: str
    replaced: str
    regimen: list[str]
    current_max_risk_score: float
    current_pairs: list[SimPair]
    candidates: list[CandidateResult]
    notes: list[str]


ReportDetail.model_rebuild()
ReviewResult.model_rebuild()
