import type { Source } from "./api";

const blank = (v: string | null | undefined) => v ?? "";
export const numOrNull = (s: string) => (s.trim() === "" ? null : Number(s));

export interface LabFields {
  test_name: string;
  value: string;
  unit: string;
  reference_range: string;
}
export interface MedFields {
  name: string;
  dose_amount: string;
  dose_unit: string;
  frequency: string;
}

export function labSource(
  row: LabFields,
  original: { test_name: string; value: string; unit: string | null; reference_range: string | null } | null,
): Source {
  if (!original) return "manual";
  return original.test_name === row.test_name &&
    original.value === row.value &&
    blank(original.unit) === row.unit &&
    blank(original.reference_range) === row.reference_range
    ? "extracted"
    : "corrected";
}

export function medSource(
  row: MedFields & { existing_medication_id: string | null },
  original: { name: string; dose_amount: number | null; dose_unit: string | null; frequency: string | null } | null,
): Source | "existing" {
  if (row.existing_medication_id) return "existing";
  if (!original) return "manual";
  return original.name === row.name &&
    original.dose_amount === numOrNull(row.dose_amount) &&
    blank(original.dose_unit) === row.dose_unit &&
    blank(original.frequency) === row.frequency
    ? "extracted"
    : "corrected";
}
