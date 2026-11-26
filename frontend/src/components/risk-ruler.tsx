import type { Tier } from "@/lib/api";
import { TIER_LABEL } from "@/lib/format";

const BANDS: { tier: Tier; from: number; to: number; color: string }[] = [
  { tier: "none", from: 0, to: 2, color: "var(--tier-none)" },
  { tier: "mild", from: 2, to: 4, color: "var(--tier-mild)" },
  { tier: "moderate", from: 4, to: 7, color: "var(--tier-moderate)" },
  { tier: "severe", from: 7, to: 10, color: "var(--tier-severe)" },
];

export function RiskRuler({
  score,
  threshold,
  compareTo,
  size = "lg",
}: {
  score: number;
  threshold: number;
  compareTo?: number | null;
  size?: "lg" | "sm";
}) {
  const pct = (v: number) => `${Math.min(100, Math.max(0, v * 10))}%`;
  const thresholdScore = threshold * 10;
  const tall = size === "lg";
  return (
    <figure
      role="img"
      aria-label={`Risk score ${score.toFixed(1)} out of 10. Alert threshold ${thresholdScore.toFixed(1)}.`}
      className="w-full select-none"
    >
      <div className={`relative ${tall ? "pt-7 pb-9" : "pt-5 pb-6"}`}>
        <div className="absolute top-0 -translate-x-1/2 text-center" style={{ left: pct(score) }}>
          <span className={`block font-bold text-ink ${tall ? "text-sm" : "text-xs"}`}>{score.toFixed(1)}</span>
          <span aria-hidden className="mx-auto block h-0 w-0 border-x-[6px] border-t-[7px] border-x-transparent border-t-ink" />
        </div>
        {compareTo != null && (
          <div className="absolute -translate-x-1/2 text-center" style={{ left: pct(compareTo), bottom: tall ? 4 : 0 }}>
            <span aria-hidden className="mx-auto block h-0 w-0 border-x-[5px] border-b-[6px] border-x-transparent border-b-ink-soft" />
            <span className="block text-[11px] text-ink-soft">now {compareTo.toFixed(1)}</span>
          </div>
        )}
        <div className={`flex gap-[2px] overflow-hidden rounded-[4px] ${tall ? "h-4" : "h-2.5"}`}>
          {BANDS.map((b) => (
            <div key={b.tier} style={{ flexGrow: b.to - b.from, background: b.color }} title={`${TIER_LABEL[b.tier]} tier: ${b.from}–${b.to}`} />
          ))}
        </div>
        <div
          className="absolute -translate-x-1/2"
          style={{ left: pct(thresholdScore), top: tall ? 22 : 16, height: tall ? 28 : 18 }}
        >
          <span aria-hidden className="block h-full border-l-2 border-dashed border-ink" />
        </div>
        {tall && (
          <>
            <div className="absolute inset-x-0 mt-1 flex text-[11px] text-ink-soft">
              {BANDS.map((b) => (
                <span key={b.tier} style={{ flexGrow: b.to - b.from }} className="truncate pl-0.5">
                  {TIER_LABEL[b.tier]}
                </span>
              ))}
            </div>
            <span
              className="absolute mt-5 -translate-x-1/2 text-[11px] whitespace-nowrap text-ink"
              style={{ left: pct(thresholdScore) }}
            >
              alert at {thresholdScore.toFixed(1)}
            </span>
          </>
        )}
      </div>
    </figure>
  );
}
