export type Sex = "M" | "F";
export type Source = "extracted" | "corrected" | "manual";

export interface Patient {
  id: string;
  display_name: string | null;
  birth_date: string;
  sex: Sex;
  history_confirmed_at: string | null;
}
export interface Me {
  user: { id: string; email: string; is_active: boolean; created_at: string };
  patient: Patient | null;
}

export interface ReportSummary {
  id: string;
  original_filename: string;
  file_type: "pdf" | "png" | "jpeg";
  file_size: number;
  uploaded_at: string;
  report_date: string | null;
  specimen_date: string | null;
  status: "uploaded" | "processing" | "extracted" | "failed" | "verified";
  failure_code: string | null;
  failure_message: string | null;
  measurement_count: number;
  prediction_count: number;
  latest_prediction_id: string | null;
}

export interface DraftLab {
  index: number;
  test_name: string;
  value: string;
  unit: string | null;
  reference_range: string | null;
  specimen: string | null;
  method: string | null;
  suggested_feature: string | null;
  suggestion_note: string | null;
  normalized_preview: { value: number | null; unit: string | null; note: string | null; error: string | null; warning: string | null };
  found_in_source: boolean;
}
export interface DraftMedication {
  index: number;
  name: string;
  dose_amount: number | null;
  dose_unit: string | null;
  frequency: string | null;
  resolved_key: string | null;
  candidates: string[];
  found_in_source: boolean;
}
export interface DraftFinding {
  index: number;
  description: string;
  suggested_key: string | null;
}
export interface OcrCheck {
  engine: "tesseract";
  mean_confidence: number | null;
  redacted_lines: number;
  verified_with_images: boolean;
  pages: number;
  corrections: { ocr_text: string; image_text: string }[];
}
export interface Draft {
  text_method: "pdf_text" | "ocr";
  ocr: OcrCheck | null;
  report_date: string | null;
  specimen_date: string | null;
  notes: string[];
  labs: DraftLab[];
  medications: DraftMedication[];
  diagnoses: DraftFinding[];
  allergies: DraftFinding[];
}

export interface Lab {
  id: string;
  report_id: string | null;
  test_name: string;
  original_value: string;
  original_unit: string | null;
  normalized_value: number | null;
  normalized_unit: string | null;
  model_feature: string | null;
  conversion_note: string | null;
  reference_range: string | null;
  measured_at: string;
  source: Source;
  status: string;
  created_at: string;
}

export interface Medication {
  id: string;
  name: string;
  model_drug_key: string | null;
  dose_amount: number | null;
  dose_unit: string | null;
  frequency: string | null;
  start_date: string;
  end_date: string | null;
  end_reason: string | null;
  source: Source;
  source_report_id: string | null;
  supersedes_id: string | null;
  created_at: string;
}

export interface PredictionSummary {
  id: string;
  created_at: string;
  report_id: string | null;
  model_version: string;
  pairs_scored: number;
  pairs_unscorable: number;
  max_calibrated_probability: number | null;
  max_risk_score: number | null;
  max_risk_tier: Tier | null;
  any_alert: boolean;
}

export interface ReportDetail extends ReportSummary {
  text_method: string | null;
  extraction_model: string | null;
  draft: Draft | null;
  labs: Lab[];
  medications: Medication[];
  predictions: PredictionSummary[];
}

export type Tier = "none" | "mild" | "moderate" | "severe";

export interface Issue {
  code: string;
  message: string;
  blocking: boolean;
}
export interface LabUsed {
  feature: string;
  label: string;
  unit: string;
  value: number | null;
  imputed_value: number | null;
  measured_at: string | null;
  days_old: number | null;
  measurement_id: string | null;
  report_id: string | null;
  source: Source | null;
}
export interface Readiness {
  ready: boolean;
  issues: Issue[];
  labs: LabUsed[];
  scorable_medications: number;
  unresolved_medications: string[];
  pair_count: number;
}

export interface Contribution {
  feature: string;
  label: string;
  value: number;
  shap: number;
}
export interface MedSnapshot {
  medication_id?: string;
  name?: string;
  model_drug_key?: string | null;
  dose_amount?: number | null;
  dose_unit?: string | null;
  frequency?: string | null;
}
export interface Pair {
  position: number;
  drug_a: string;
  drug_b: string;
  drug_a_medication: MedSnapshot;
  drug_b_medication: MedSnapshot;
  raw_probability: number;
  calibrated_probability: number;
  risk_score: number;
  risk_tier: Tier;
  alert: boolean;
  shap_base_value: number | null;
  top_contributions: Contribution[];
}
export interface Changes {
  previous_prediction_id: string;
  model_version_changed: boolean;
  medications_added: string[];
  medications_removed: string[];
  labs_changed: string[];
  patient_history_changed: boolean;
}
export interface PredictionDetail extends PredictionSummary {
  preprocessing_version: string;
  regimen_id: string;
  decision_threshold: number;
  pairs: Pair[];
  unscorable: { medication_id: string; name: string; reason: string }[];
  labs_used: LabUsed[];
  patient_inputs: { sex: Sex; birth_year: number; age_feature: number; conditions: string[]; allergies: string[] };
  changes: Changes | null;
}

export interface ChecklistItem {
  key: string;
  label: string;
  present: boolean;
  sources: string[];
}
export interface ClinicalHistory {
  history_confirmed_at: string | null;
  conditions: ChecklistItem[];
  allergies: ChecklistItem[];
  other_diagnoses: string[];
  other_allergies: string[];
}

export interface SimPair {
  drug_a: string;
  drug_b: string;
  calibrated_probability: number;
  risk_score: number;
  risk_tier: Tier;
  alert: boolean;
  baseline_risk_score: number | null;
  delta_risk_score: number | null;
  top_contributions: Contribution[];
}
export interface SimulateOut {
  model_version: string;
  pairs: SimPair[];
  max_risk_score: number | null;
  baseline_max_risk_score: number | null;
  delta_max_risk_score: number | null;
  notes: string[];
}

export interface ModelInfo {
  model_version: string;
  preprocessing_version: string;
  decision_threshold: number;
  test_metrics: Record<string, number>;
  labs: { key: string; label: string; unit: string }[];
  lab_imputation_medians: Record<string, number>;
  components: Record<string, { available: boolean; detail?: string; illustrative?: boolean; language?: string; model?: string }>;
}

export interface DoseSurface {
  illustrative: true;
  axis_a: { label: string; values: number[] };
  axis_b: { label: string; values: number[] };
  severity: number[][];
  scale: { min: number; max: number };
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public detail: unknown,
  ) {
    super(message);
  }
}

function csrfToken(): string | undefined {
  if (typeof document === "undefined") return undefined;
  return document.cookie
    .split("; ")
    .find((c) => c.startsWith("mg_csrf="))
    ?.slice("mg_csrf=".length);
}

export function errorMessage(detail: unknown, fallback = "Something went wrong."): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const first = detail[0] as { msg?: string; loc?: unknown[] } | undefined;
    if (first?.msg) {
      const field = first.loc?.filter((p) => typeof p === "string" && p !== "body").join(" ");
      return field ? `${field}: ${first.msg}` : first.msg;
    }
  }
  if (detail && typeof detail === "object" && "message" in detail) return String((detail as { message: unknown }).message);
  return fallback;
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const token = csrfToken();
  if (method !== "GET" && token) headers.set("X-CSRF-Token", token);
  const res = await fetch(`/api${path}`, { ...init, method, headers, credentials: "same-origin" });
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = body?.detail;
    throw new ApiError(res.status, errorMessage(detail, `Request failed (${res.status}).`), detail);
  }
  return body as T;
}

export const post = <T>(path: string, data?: unknown) =>
  api<T>(path, { method: "POST", body: data === undefined ? undefined : JSON.stringify(data) });
export const put = <T>(path: string, data: unknown) => api<T>(path, { method: "PUT", body: JSON.stringify(data) });
export const patch = <T>(path: string, data: unknown) => api<T>(path, { method: "PATCH", body: JSON.stringify(data) });

export interface CandidateResult {
  candidate: string;
  max_risk_score: number;
  max_risk_tier: Tier;
  any_alert: boolean;
  delta_vs_current: number;
  pairs: SimPair[];
}
export interface CompareOut {
  model_version: string;
  replaced: string;
  regimen: string[];
  current_max_risk_score: number;
  current_pairs: SimPair[];
  candidates: CandidateResult[];
  notes: string[];
}
