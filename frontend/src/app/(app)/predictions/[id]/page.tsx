"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import type { ClinicalHistory, Pair, PredictionDetail, LabUsed } from "@/lib/api";
import { dose, formatDate, formatDateTime, percent, SOURCE_LABEL } from "@/lib/format";
import { useApi } from "@/lib/use-api";
import { RiskRuler } from "@/components/risk-ruler";
import { explainPair, imputedFeatures } from "@/lib/explain";
import { ShapBars } from "@/components/shap-bars";
import { Notice, Spinner, TierBadge } from "@/components/ui";

function PairCard({ pair, threshold, labsUsed }: { pair: Pair; threshold: number; labsUsed: LabUsed[] }) {
  return (
    <article className="panel p-5 sm:p-6">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-xl font-bold">
            {pair.drug_a_medication.name ?? pair.drug_a} <span className="font-normal text-ink-soft">with</span>{" "}
            {pair.drug_b_medication.name ?? pair.drug_b}
          </h3>
          <p className="mt-1 text-sm text-ink-soft">
            {dose(pair.drug_a_medication)} · {dose(pair.drug_b_medication)}
          </p>
          <p className="text-sm text-ink-soft">Model drug names: {pair.drug_a} / {pair.drug_b}</p>
        </div>
        <div className="text-right">
          <TierBadge tier={pair.risk_tier} />
          <p className={`mt-1 text-sm font-semibold ${pair.alert ? "text-danger" : "text-ink-soft"}`}>
            {pair.alert ? "Above alert threshold" : "Below alert threshold"}
          </p>
        </div>
      </header>

      <div className="mt-4">
        <RiskRuler score={pair.risk_score} threshold={threshold} />
      </div>

      <dl className="mt-2 grid gap-4 text-sm sm:grid-cols-3">
        <div>
          <dt className="text-ink-soft">Risk score</dt>
          <dd className="text-lg font-bold">{pair.risk_score.toFixed(1)} / 10</dd>
        </div>
        <div>
          <dt className="text-ink-soft">Calibrated probability</dt>
          <dd className="text-lg font-bold">{percent(pair.calibrated_probability)}</dd>
        </div>
        <div>
          <dt className="text-ink-soft">Uncalibrated model output</dt>
          <dd className="text-lg">{percent(pair.raw_probability)}</dd>
        </div>
      </dl>

      <div className="mt-5 border-t border-line pt-4">
        <h4 className="font-semibold">What drove this score</h4>
        <p className="mt-1 max-w-3xl text-[15px]">{explainPair(pair.top_contributions, labsUsed, pair.risk_tier)}</p>
        <details className="mt-3">
          <summary className="cursor-pointer text-sm font-semibold text-action">Show the numbers</summary>
          <div className="mt-3">
            <ShapBars items={pair.top_contributions} imputed={imputedFeatures(pair.top_contributions, labsUsed)} />
          </div>
        </details>
      </div>

      {pair.alert && (
        <p className="mt-4 flex flex-wrap gap-x-4 gap-y-1 border-t border-line pt-3 text-sm">
          <span className="text-ink-soft">Questions for your doctor? Compare what the model says about replacing</span>
          <Link href={`/what-if?replace=${encodeURIComponent(pair.drug_a)}`} className="font-semibold text-action underline-offset-2 hover:underline">
            {pair.drug_a_medication.name ?? pair.drug_a}
          </Link>
          <Link href={`/what-if?replace=${encodeURIComponent(pair.drug_b)}`} className="font-semibold text-action underline-offset-2 hover:underline">
            {pair.drug_b_medication.name ?? pair.drug_b}
          </Link>
        </p>
      )}
    </article>
  );
}

export default function PredictionPage() {
  const { id } = useParams<{ id: string }>();
  const { data: p, error } = useApi<PredictionDetail>(`/predictions/${id}`);
  const history = useApi<ClinicalHistory>("/patient/clinical-history");

  if (error) return <Notice tone="error" title="This assessment could not be opened">{error}</Notice>;
  if (!p) return <Spinner label="Loading assessment" />;

  const label = (key: string) =>
    [...(history.data?.conditions ?? []), ...(history.data?.allergies ?? [])].find((x) => x.key === key)?.label ?? key;
  const pairs = [...p.pairs].sort((a, b) => b.calibrated_probability - a.calibrated_probability);
  const c = p.changes;

  return (
    <div className="space-y-8">
      <div>
        <Link href="/" className="btn-quiet -ml-2 text-sm">Back to overview</Link>
        <h1 className="page-title mt-1">Interaction assessment</h1>
        <p className="mt-1 text-ink-soft">
          {formatDateTime(p.created_at)}
          {p.report_id && (
            <>
              {" "}· from <Link href={`/reports/${p.report_id}`} className="text-action underline">this report</Link>
            </>
          )}
        </p>
      </div>

      <div className="flex flex-wrap gap-3">
        <Link href={`/predictions/${p.id}/summary`} className="btn-primary">Prepare a summary for your doctor</Link>
      </div>

      <details className="panel p-5">
        <summary className="cursor-pointer font-semibold">How to read these numbers</summary>
        <dl className="mt-3 space-y-2 text-[15px]">
          <div><dt className="inline font-semibold">Calibrated probability: </dt><dd className="inline text-ink-soft">the model&apos;s estimate that this drug pair is a known interacting pair for a patient with your inputs. It was calibrated so its probabilities better match observed rates in its test data.</dd></div>
          <div><dt className="inline font-semibold">Risk score: </dt><dd className="inline text-ink-soft">the same probability on a 0–10 scale (probability × 10).</dd></div>
          <div><dt className="inline font-semibold">Tier: </dt><dd className="inline text-ink-soft">a band of the score (low under 2, mild 2–4, moderate 4–7, high 7+).</dd></div>
          <div><dt className="inline font-semibold">Alert threshold: </dt><dd className="inline text-ink-soft">pairs at or above a probability of {percent(p.decision_threshold, 2)} are flagged. The model was tuned so that this cutoff balanced missed and false alerts on test data.</dd></div>
          <div><dt className="inline font-semibold">Doses: </dt><dd className="inline text-ink-soft">recorded for your reference but not used by this model.</dd></div>
        </dl>
      </details>

      {c && (
        <section className="panel space-y-2 p-5">
          <h2 className="section-title">What changed since your previous assessment</h2>
          <ul className="list-disc space-y-1 pl-5 text-[15px]">
            {c.model_version_changed && (
              <li className="font-semibold">A different model version produced this result, so scores are not directly comparable.</li>
            )}
            {c.medications_added.length > 0 && <li>Medications added: {c.medications_added.join(", ")}</li>}
            {c.medications_removed.length > 0 && <li>Medications removed: {c.medications_removed.join(", ")}</li>}
            {c.labs_changed.length > 0 && <li>Lab values updated: {c.labs_changed.join(", ")}</li>}
            {c.patient_history_changed && <li>Your conditions, allergies or profile changed.</li>}
            {!c.model_version_changed && !c.medications_added.length && !c.medications_removed.length && !c.labs_changed.length && !c.patient_history_changed && (
              <li>No inputs changed.</li>
            )}
          </ul>
          {(c.medications_added.length > 0 || c.medications_removed.length > 0) && (
            <p className="text-sm text-ink-soft">Different medication lists produce different pairs, so compare pair by pair rather than the highest score.</p>
          )}
          <Link href={`/predictions/${c.previous_prediction_id}`} className="btn-quiet -ml-2 text-sm">Open previous assessment</Link>
        </section>
      )}

      <section className="space-y-4">
        <h2 className="section-title">
          {pairs.length} medication pair{pairs.length === 1 ? "" : "s"} scored
        </h2>
        {pairs.map((pair) => <PairCard key={pair.position} pair={pair} threshold={p.decision_threshold} labsUsed={p.labs_used} />)}
        {p.unscorable.length > 0 && (
          <Notice title="Not scored">
            <ul className="list-disc pl-5">
              {p.unscorable.map((u) => (
                <li key={u.medication_id}>
                  {u.name}: {u.reason === "not_in_model_vocabulary" ? "not in the model's drug list" : "listed twice under the same drug"}
                </li>
              ))}
            </ul>
          </Notice>
        )}
      </section>

      <section className="space-y-3">
        <h2 className="section-title">Inputs used</h2>
        <div className="panel overflow-x-auto">
          <table className="w-full min-w-[34rem] text-left text-[15px]">
            <thead className="border-b border-line text-sm text-ink-soft">
              <tr>
                <th className="px-4 py-2 font-semibold">Lab</th>
                <th className="px-4 py-2 font-semibold">Value used</th>
                <th className="px-4 py-2 font-semibold">Measured</th>
                <th className="px-4 py-2 font-semibold">Source</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {p.labs_used.map((l) => (
                <tr key={l.feature}>
                  <td className="px-4 py-2">{l.label}</td>
                  <td className="px-4 py-2">
                    {l.value !== null ? `${l.value} ${l.unit}` : (
                      <span className="text-ink-soft">Not on file. Model default {l.imputed_value} {l.unit} with a &quot;not tested&quot; flag</span>
                    )}
                  </td>
                  <td className="px-4 py-2">
                    {l.measured_at ? <>{formatDate(l.measured_at)}{l.days_old !== null && l.days_old > 365 && <span className="text-[#7a6200]"> (over a year before)</span>}</> : "—"}
                  </td>
                  <td className="px-4 py-2">
                    {l.source ? (
                      l.report_id ? <Link href={`/reports/${l.report_id}`} className="text-action underline">{SOURCE_LABEL[l.source]}</Link> : SOURCE_LABEL[l.source]
                    ) : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <dl className="grid gap-4 text-[15px] sm:grid-cols-3">
          <div>
            <dt className="text-sm text-ink-soft">Age and sex</dt>
            <dd>{p.patient_inputs.age_feature} years (model reference year 2026), {p.patient_inputs.sex === "M" ? "male" : "female"}</dd>
          </div>
          <div>
            <dt className="text-sm text-ink-soft">Conditions</dt>
            <dd>{p.patient_inputs.conditions.length ? p.patient_inputs.conditions.map(label).join(", ") : "None of the model's listed conditions"}</dd>
          </div>
          <div>
            <dt className="text-sm text-ink-soft">Allergies</dt>
            <dd>{p.patient_inputs.allergies.length ? p.patient_inputs.allergies.map(label).join(", ") : "None of the model's listed allergies"}</dd>
          </div>
        </dl>
        <p className="text-sm text-ink-soft">
          Model version {p.model_version} · preprocessing {p.preprocessing_version}. The exact inputs are stored with this
          assessment so it can be reproduced.
        </p>
      </section>
    </div>
  );
}
