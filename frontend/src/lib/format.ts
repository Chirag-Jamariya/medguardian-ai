import type { Source, Tier } from "./api";

export const TIER_LABEL: Record<Tier, string> = {
  none: "Low",
  mild: "Mild",
  moderate: "Moderate",
  severe: "High",
};

export const SOURCE_LABEL: Record<Source, string> = {
  extracted: "From report",
  corrected: "Corrected by you",
  manual: "Entered by you",
};

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
  return d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function percent(p: number | null | undefined, digits = 1): string {
  if (p === null || p === undefined) return "—";
  return `${(p * 100).toFixed(digits)}%`;
}

export function bytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export const REPORT_STATUS: Record<string, string> = {
  uploaded: "Queued",
  processing: "Reading report",
  extracted: "Ready for your review",
  failed: "Needs attention",
  verified: "Confirmed",
};

export function dose(m: { dose_amount?: number | null; dose_unit?: string | null; frequency?: string | null }): string {
  const parts = [m.dose_amount != null ? `${m.dose_amount}${m.dose_unit ? ` ${m.dose_unit}` : ""}` : null, m.frequency];
  return parts.filter(Boolean).join(", ") || "Dose not recorded";
}
