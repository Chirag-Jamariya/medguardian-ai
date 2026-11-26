import type { Contribution } from "@/lib/api";

const UP = "var(--tier-moderate)";
const DOWN = "var(--action)";

function shown(c: Contribution, imputed: Set<string>): string {
  if (imputed.has(c.feature)) return `not on file (default ${Math.round(c.value * 100) / 100} used)`;
  if (c.label.endsWith("not on file") || c.label.startsWith("Condition:") || c.label.startsWith("Allergy:")) {
    return c.value === 1 ? "yes" : "no";
  }
  if (c.feature === "GENDER") return c.value === 1 ? "male" : "female";
  if (c.feature.endsWith("_freq")) return c.value.toFixed(3);
  return String(Math.round(c.value * 100) / 100);
}

export function ShapBars({ items, imputed = new Set() }: { items: Contribution[]; imputed?: Set<string> }) {
  if (!items.length) return <p className="text-ink-soft">No feature contributions were recorded.</p>;
  const max = Math.max(...items.map((c) => Math.abs(c.shap)));
  return (
    <div>
      <div className="mb-2 flex justify-between text-xs text-ink-soft">
        <span className="flex items-center gap-1.5">
          <span aria-hidden className="h-2.5 w-2.5 rounded-sm" style={{ background: DOWN }} /> lowers the score
        </span>
        <span className="flex items-center gap-1.5">
          raises the score <span aria-hidden className="h-2.5 w-2.5 rounded-sm" style={{ background: UP }} />
        </span>
      </div>
      <ul className="space-y-1.5">
        {items.map((c) => {
          const w = `${(Math.abs(c.shap) / max) * 50}%`;
          const up = c.shap > 0;
          return (
            <li
              key={c.feature}
              className="grid grid-cols-1 gap-x-3 sm:grid-cols-[minmax(0,15rem)_1fr]"
              title={`${c.label}: input ${shown(c, imputed)}, SHAP ${c.shap > 0 ? "+" : ""}${c.shap.toFixed(3)}`}
            >
              <span className="truncate text-sm">
                {c.label} <span className="text-ink-soft">= {shown(c, imputed)}</span>
              </span>
              <span className="relative h-5">
                <span aria-hidden className="absolute inset-y-0 left-1/2 border-l border-line" />
                <span
                  aria-hidden
                  className={`absolute top-1 h-3 ${up ? "rounded-r-[4px]" : "rounded-l-[4px]"}`}
                  style={{ width: w, background: up ? UP : DOWN, [up ? "left" : "right"]: "50%" }}
                />
                <span className="sr-only">
                  {up ? "raises" : "lowers"} the score by {Math.abs(c.shap).toFixed(3)} log-odds
                </span>
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
