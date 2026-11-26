"use client";

import { useState } from "react";
import { post, type CompareOut, type SimPair } from "@/lib/api";
import { TIER_LABEL } from "@/lib/format";
import { DrugMatcher } from "./drug-matcher";
import { Notice, TierBadge } from "./ui";

function PairList({ pairs, highlight }: { pairs: SimPair[]; highlight?: string }) {
  return (
    <ul className="space-y-1 text-sm">
      {[...pairs]
        .sort((a, b) => b.risk_score - a.risk_score)
        .map((p) => (
          <li key={`${p.drug_a}|${p.drug_b}`} className="flex flex-wrap justify-between gap-2">
            <span className={highlight && (p.drug_a === highlight || p.drug_b === highlight) ? "font-semibold" : ""}>
              {p.drug_a} + {p.drug_b}
            </span>
            <span className="text-ink-soft">
              {p.risk_score.toFixed(1)} / 10 · {TIER_LABEL[p.risk_tier]}
              {p.alert && <span className="font-semibold text-danger"> · alert</span>}
            </span>
          </li>
        ))}
    </ul>
  );
}

export function CompareAlternatives({ regimen, initialReplace }: { regimen: string[]; initialReplace: string | null }) {
  const [replace, setReplace] = useState<string>(initialReplace && regimen.includes(initialReplace) ? initialReplace : regimen[0] ?? "");
  const [candidates, setCandidates] = useState<string[]>([]);
  const [picker, setPicker] = useState<string | null>(null);
  const [result, setResult] = useState<CompareOut | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (regimen.length < 2) {
    return <p className="text-ink-soft">Add at least two medicines matched to the model&apos;s list to compare replacements.</p>;
  }

  async function run() {
    setBusy(true);
    setError(null);
    try {
      setResult(await post<CompareOut>("/predictions/compare-alternatives", { replace_key: replace, candidate_keys: candidates }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "The comparison failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-5">
      <div className="grid gap-5 md:grid-cols-2">
        <div>
          <label htmlFor="cmp-replace" className="label">Medicine to replace</label>
          <select id="cmp-replace" className="field" value={replace} onChange={(e) => {
            setReplace(e.target.value);
            setCandidates((c) => c.filter((x) => x !== e.target.value));
            setResult(null);
          }}>
            {regimen.map((k) => <option key={k} value={k}>{k}</option>)}
          </select>
        </div>
        <div>
          <DrugMatcher
            label="Add a candidate to compare"
            value={picker}
            candidates={[]}
            onChange={(v) => {
              if (v && !regimen.includes(v) && !candidates.includes(v) && candidates.length < 8) setCandidates([...candidates, v]);
              setPicker(null);
              setResult(null);
            }}
          />
          {candidates.length > 0 && (
            <ul className="mt-2 flex flex-wrap gap-2">
              {candidates.map((c) => (
                <li key={c} className="inline-flex items-center gap-1 rounded-full border border-line bg-surface px-3 py-1 text-sm">
                  {c}
                  <button type="button" aria-label={`Remove ${c}`} className="ml-1 text-ink-soft hover:text-danger"
                          onClick={() => { setCandidates(candidates.filter((x) => x !== c)); setResult(null); }}>
                    ×
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      <button className="btn-primary" disabled={busy || !replace || candidates.length === 0} onClick={run}>
        {busy ? "Comparing…" : `Compare ${candidates.length || ""} candidate${candidates.length === 1 ? "" : "s"}`}
      </button>
      {error && <Notice tone="error">{error}</Notice>}

      {result && (
        <div className="space-y-4" aria-live="polite">
          <p className="text-[15px]">
            Shown in the order you added them.
          </p>
          <div className="grid gap-4 lg:grid-cols-2">
            <article className="panel p-4">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h3 className="font-bold">Current list (with {result.replaced})</h3>
                <span className="text-sm text-ink-soft">highest {result.current_max_risk_score.toFixed(1)} / 10</span>
              </div>
              <div className="mt-3"><PairList pairs={result.current_pairs} highlight={result.replaced} /></div>
            </article>
            {result.candidates.map((c) => (
              <article key={c.candidate} className="panel p-4">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <h3 className="font-bold">With {c.candidate} instead</h3>
                  <TierBadge tier={c.max_risk_tier} />
                </div>
                <p className="mt-1 text-sm text-ink-soft">
                  Highest pair {c.max_risk_score.toFixed(1)} / 10 ({c.delta_vs_current > 0 ? "+" : ""}{c.delta_vs_current.toFixed(1)} vs
                  current){c.any_alert && <span className="font-semibold text-danger"> · at least one alert</span>}
                </p>
                <div className="mt-3"><PairList pairs={c.pairs} highlight={c.candidate} /></div>
              </article>
            ))}
          </div>
          <ul className="list-disc space-y-1 pl-5 text-sm text-ink-soft">{result.notes.map((n) => <li key={n}>{n}</li>)}</ul>
        </div>
      )}
    </div>
  );
}
