import type { Source, Tier } from "@/lib/api";
import { SOURCE_LABEL, TIER_LABEL } from "@/lib/format";

const SOURCE_STYLE: Record<Source, string> = {
  extracted: "border-src-extracted/40 bg-src-extracted/8 text-src-extracted",
  corrected: "border-src-corrected/40 bg-src-corrected/8 text-src-corrected",
  manual: "border-src-manual/40 bg-src-manual/8 text-src-manual",
};

export function SourceChip({ source }: { source: Source }) {
  return (
    <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-semibold ${SOURCE_STYLE[source]}`}>
      {SOURCE_LABEL[source]}
    </span>
  );
}

export const TIER_BG: Record<Tier, string> = {
  none: "bg-tier-none",
  mild: "bg-tier-mild",
  moderate: "bg-tier-moderate",
  severe: "bg-tier-severe",
};

export function TierBadge({ tier }: { tier: Tier }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-sm font-bold text-ink">
      <span aria-hidden className={`h-2.5 w-2.5 rounded-full ${TIER_BG[tier]}`} />
      {TIER_LABEL[tier]} tier
    </span>
  );
}

type Tone = "info" | "warn" | "error" | "success";
const TONE: Record<Tone, string> = {
  info: "border-action/30 bg-action/5",
  warn: "border-[#b08d00]/50 bg-[#b08d00]/8",
  error: "border-danger/40 bg-danger/5",
  success: "border-src-manual/40 bg-src-manual/8",
};

export function Notice({ tone = "info", title, children }: { tone?: Tone; title?: string; children?: React.ReactNode }) {
  return (
    <div role={tone === "error" ? "alert" : "status"} className={`rounded-md border px-4 py-3 text-[15px] ${TONE[tone]}`}>
      {title && <p className="font-bold">{title}</p>}
      {children && <div className={title ? "mt-1 text-ink-soft" : ""}>{children}</div>}
    </div>
  );
}


export function Spinner({ label }: { label: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-ink-soft" role="status">
      <span aria-hidden className="h-4 w-4 animate-spin rounded-full border-2 border-line border-t-action" />
      {label}
    </span>
  );
}
