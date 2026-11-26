"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { post, type DoseSurface, type Medication, type ModelInfo, type Readiness, type SimulateOut } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { CompareAlternatives } from "@/components/compare-alternatives";
import { DrugMatcher } from "@/components/drug-matcher";
import { RiskRuler } from "@/components/risk-ruler";
import { Notice, Spinner, TierBadge } from "@/components/ui";

function DoseSurfaceGrid({ surface }: { surface: DoseSurface }) {
  const [hover, setHover] = useState<{ a: number; b: number; v: number } | null>(null);
  const { min, max } = surface.scale;
  return (
    <div>
      <p className="mb-2 text-sm text-ink-soft">
        {hover ? `Dose A ${hover.a}, dose B ${hover.b}: severity ${hover.v}` : "Hover a cell to read its value. Darker means higher on the 0.5–10 severity scale."}
      </p>
      <div className="flex gap-2">
        <span className="self-center text-xs text-ink-soft [writing-mode:vertical-rl] rotate-180">{surface.axis_b.label}</span>
        <div className="min-w-0 flex-1">
          <div
            className="grid gap-[2px]"
            style={{ gridTemplateColumns: `repeat(${surface.axis_a.values.length}, minmax(0, 1fr))` }}
            role="img"
            aria-label="Illustrative dose surface heat map"
            onMouseLeave={() => setHover(null)}
          >
            {[...surface.severity].reverse().map((row, ri) => {
              const b = surface.axis_b.values[surface.axis_b.values.length - 1 - ri];
              return row.map((v, ci) => (
                <div
                  key={`${ri}-${ci}`}
                  className="aspect-square rounded-[2px]"
                  style={{ background: `color-mix(in oklch, var(--action) ${Math.round(((v - min) / (max - min)) * 90 + 6)}%, white)` }}
                  onMouseEnter={() => setHover({ a: surface.axis_a.values[ci], b, v })}
                />
              ));
            })}
          </div>
          <div className="mt-1 flex justify-between text-xs text-ink-soft">
            <span>{surface.axis_a.values[0]}</span>
            <span>{surface.axis_a.label}</span>
            <span>{surface.axis_a.values.at(-1)}</span>
          </div>
        </div>
      </div>
    </div>
  );
}

function WhatIf() {
  const active = useApi<Medication[]>("/medications");
  const readiness = useApi<Readiness>("/predictions/readiness");
  const info = useApi<ModelInfo>("/model/info");
  const [chosenKeys, setKeys] = useState<string[] | null>(null);
  const [editedLabs, setLabs] = useState<Record<string, string> | null>(null);
  const [adding, setAdding] = useState<string | null>(null);
  const [result, setResult] = useState<SimulateOut | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [surface, setSurface] = useState<DoseSurface | null>(null);
  const replaceParam = useSearchParams().get("replace");
  const compareRef = useRef<HTMLElement>(null);
  const loaded = !!(active.data && readiness.data && info.data);
  useEffect(() => {
    if (loaded && replaceParam) compareRef.current?.scrollIntoView({ block: "start" });
  }, [loaded, replaceParam]);

  if (!active.data || !readiness.data || !info.data) return <Spinner label="Loading" />;

  const keys = chosenKeys ?? Array.from(new Set(active.data.map((m) => m.model_drug_key).filter((k): k is string => !!k)));
  const originalLab: Record<string, string> = Object.fromEntries(readiness.data.labs.map((l) => [l.feature, l.value?.toString() ?? ""]));
  const labs = editedLabs ?? originalLab;
  async function run() {
    setBusy(true);
    setError(null);
    const overrides: Record<string, number | null> = {};
    for (const [k, v] of Object.entries(labs)) if (v !== originalLab[k]) overrides[k] = v.trim() === "" ? null : Number(v);
    try {
      setResult(await post<SimulateOut>("/predictions/simulate", { medication_keys: keys, lab_overrides: overrides }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "The simulation failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-8">
      <div>
        <h1 className="page-title">What-if</h1>
        <p className="mt-1 max-w-2xl text-ink-soft">
          Try a different set of medicines or lab values and see how the same model scores it.
        </p>
      </div>

      <section ref={compareRef} aria-labelledby="compare" className="panel scroll-mt-4 space-y-4 p-5">
        <div>
          <h2 id="compare" className="section-title">Compare replacements for one medicine</h2>
          <p className="mt-1 max-w-2xl text-sm text-ink-soft">
            Pick a medicine on your list and the candidates you want to ask your doctor about. The model scores your whole
            list with each swap.
          </p>
        </div>
        <CompareAlternatives
          key={replaceParam ?? ""}
          regimen={Array.from(new Set(active.data.map((m) => m.model_drug_key).filter((k): k is string => !!k)))}
          initialReplace={replaceParam}
        />
      </section>

      <h2 className="section-title">Free-form simulation</h2>
      <div className="grid gap-6 lg:grid-cols-2">
        <section className="panel space-y-3 p-5">
          <h2 className="section-title">Medicines</h2>
          <ul className="space-y-2">
            {keys.map((k) => (
              <li key={k} className="flex items-center justify-between gap-3 rounded-md border border-line px-3 py-2">
                <span>{k}</span>
                <button className="btn-quiet text-sm text-danger" onClick={() => setKeys(keys.filter((x) => x !== k))}>Remove</button>
              </li>
            ))}
          </ul>
          <DrugMatcher label="Add a medicine from the model's list" value={adding} candidates={[]} onChange={(v) => {
            if (v && !keys.includes(v)) setKeys([...keys, v]);
            setAdding(null);
          }} />
          {keys.length < 2 && <p className="text-sm text-ink-soft">Choose at least two medicines.</p>}
        </section>

        <section className="panel space-y-3 p-5">
          <h2 className="section-title">Lab values</h2>
          <p className="text-sm text-ink-soft">Pre-filled with your latest confirmed values. Leave blank for &quot;not tested&quot;.</p>
          <div className="grid gap-3 sm:grid-cols-2">
            {info.data.labs.map((l) => (
              <div key={l.key}>
                <label htmlFor={`w-${l.key}`} className="mb-1 block text-xs font-semibold text-ink-soft">{l.label} ({l.unit})</label>
                <input id={`w-${l.key}`} inputMode="decimal" className={`field py-1.5 text-sm ${labs[l.key] !== originalLab[l.key] ? "border-src-corrected" : ""}`}
                       value={labs[l.key] ?? ""} onChange={(e) => setLabs({ ...labs, [l.key]: e.target.value.replace(/[^\d.]/g, "") })} />
              </div>
            ))}
          </div>
        </section>
      </div>

      <div className="flex flex-wrap items-center gap-4">
        <button className="btn-primary" disabled={busy || keys.length < 2} onClick={run}>{busy ? "Simulating…" : "Run simulation"}</button>
        <Link href="/medications" className="btn-quiet">Edit your real medication list</Link>
      </div>
      {error && <Notice tone="error">{error}</Notice>}

      {result && (
        <section className="space-y-4" aria-live="polite">
          <h2 className="section-title">Simulated scores</h2>
          {result.baseline_max_risk_score !== null && result.delta_max_risk_score !== null && (
            <p>
              Highest pair score {result.max_risk_score?.toFixed(1)} / 10, compared with {result.baseline_max_risk_score.toFixed(1)} for your
              current list ({result.delta_max_risk_score > 0 ? "+" : ""}{result.delta_max_risk_score.toFixed(1)}).
            </p>
          )}
          {result.pairs.map((p) => (
            <article key={`${p.drug_a}|${p.drug_b}`} className="panel p-5">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h3 className="font-bold">{p.drug_a} <span className="font-normal text-ink-soft">with</span> {p.drug_b}</h3>
                <TierBadge tier={p.risk_tier} />
              </div>
              <RiskRuler score={p.risk_score} threshold={info.data!.decision_threshold} compareTo={p.baseline_risk_score} size="lg" />
              <p className="text-sm text-ink-soft">
                {p.baseline_risk_score === null ? "New pair, not in your current list." : `Change from current: ${p.delta_risk_score! > 0 ? "+" : ""}${p.delta_risk_score!.toFixed(1)}`}
              </p>
            </article>
          ))}
          <ul className="list-disc space-y-1 pl-5 text-sm text-ink-soft">{result.notes.map((n) => <li key={n}>{n}</li>)}</ul>
        </section>
      )}

      <details className="panel p-5" onToggle={(e) => {
        if ((e.target as HTMLDetailsElement).open && !surface) fetch("/api/model/dose-surface").then(async (r) => r.ok && setSurface(await r.json()));
      }}>
        <summary className="cursor-pointer font-semibold">Illustrative dose surface</summary>
        <div className="mt-3 space-y-3">
          {surface ? <DoseSurfaceGrid surface={surface} /> : <Spinner label="Loading" />}
        </div>
      </details>
    </div>
  );
}

export default function WhatIfPage() {
  return (
    <Suspense fallback={<Spinner label="Loading" />}>
      <WhatIf />
    </Suspense>
  );
}
