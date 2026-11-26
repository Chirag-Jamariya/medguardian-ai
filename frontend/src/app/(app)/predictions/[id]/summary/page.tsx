"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import type { ClinicalHistory, Pair, PredictionDetail } from "@/lib/api";
import { explainPair } from "@/lib/explain";
import { dose, formatDate, formatDateTime, percent, SOURCE_LABEL, TIER_LABEL } from "@/lib/format";
import { useApi } from "@/lib/use-api";
import { useSession } from "@/components/session";
import { Notice, Spinner } from "@/components/ui";

function medName(p: Pair, side: "a" | "b"): string {
  const m = side === "a" ? p.drug_a_medication : p.drug_b_medication;
  return m.name ?? (side === "a" ? p.drug_a : p.drug_b);
}

export default function DoctorSummaryPage() {
  const { id } = useParams<{ id: string }>();
  const { me } = useSession();
  const { data: p, error } = useApi<PredictionDetail>(`/predictions/${id}`);
  const history = useApi<ClinicalHistory>("/patient/clinical-history");

  if (error) return <Notice tone="error" title="This assessment could not be opened">{error}</Notice>;
  if (!p || !history.data) return <Spinner label="Preparing summary" />;

  const label = (key: string) => [...history.data!.conditions, ...history.data!.allergies].find((x) => x.key === key)?.label ?? key;
  const pairs = [...p.pairs].sort((a, b) => b.calibrated_probability - a.calibrated_probability);
  const flagged = pairs.filter((x) => x.alert);
  const meds = Array.from(
    new Map(p.pairs.flatMap((x) => [x.drug_a_medication, x.drug_b_medication]).map((m) => [m.medication_id, m])).values(),
  );
  const patient = me.patient;

  return (
    <div className="mx-auto max-w-3xl space-y-6 text-[15px] print:text-[11pt]">
      <div className="flex flex-wrap items-center justify-between gap-3 print:hidden">
        <Link href={`/predictions/${id}`} className="btn-quiet -ml-2 text-sm">Back to assessment</Link>
        <button className="btn-primary" onClick={() => window.print()}>Print or save as PDF</button>
      </div>

      <header className="border-b-2 border-ink pb-3">
        <h1 className="font-display text-2xl font-semibold">Medication interaction summary for my doctor</h1>
        <p className="mt-1 text-ink-soft">
          {patient?.display_name ? `${patient.display_name} · ` : ""}
          {patient && `born ${formatDate(patient.birth_date)} · ${patient.sex === "M" ? "male" : "female"} · `}
          assessed {formatDateTime(p.created_at)}
        </p>
      </header>

      <section>
        <h2 className="text-lg font-bold">What the model flagged</h2>
        {flagged.length === 0 ? (
          <p className="mt-1">No medication pair was above the model&apos;s alert threshold ({percent(p.decision_threshold, 1)} probability).</p>
        ) : (
          <ul className="mt-2 space-y-3">
            {flagged.map((x) => (
              <li key={x.position} className="break-inside-avoid border-l-4 border-ink pl-3">
                <p className="font-bold">
                  {medName(x, "a")} with {medName(x, "b")}: {x.risk_score.toFixed(1)} / 10, {TIER_LABEL[x.risk_tier].toLowerCase()} tier
                </p>
                <p className="text-ink-soft">Calibrated probability {percent(x.calibrated_probability)}.</p>
                {x.top_contributions.length > 0 && <p className="mt-1">{explainPair(x.top_contributions, p.labs_used, x.risk_tier)}</p>}
                <p className="mt-1 flex flex-wrap gap-x-4 text-sm print:hidden">
                  <span className="text-ink-soft">Compare replacements for</span>
                  {(["a", "b"] as const).map((side) => (
                    <Link key={side} href={`/what-if?replace=${encodeURIComponent(side === "a" ? x.drug_a : x.drug_b)}`}
                          className="font-semibold text-action underline-offset-2 hover:underline">
                      {medName(x, side)}
                    </Link>
                  ))}
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="break-inside-avoid">
        <h2 className="text-lg font-bold">Questions I would like to ask</h2>
        <ul className="mt-2 list-disc space-y-1 pl-5">
          {flagged.map((x) => (
            <li key={x.position}>
              Is it safe for me to take {medName(x, "a")} and {medName(x, "b")} together, given my kidney and liver results?
            </li>
          ))}
          {flagged.length > 0 && <li>Should any of my medicines, or their doses, be reviewed?</li>}
          <li>Should any of my blood tests be checked more often while I take these medicines?</li>
          <li>Are there symptoms I should watch for?</li>
        </ul>
      </section>

      <section className="break-inside-avoid">
        <h2 className="text-lg font-bold">Medicines I take</h2>
        <table className="mt-2 w-full text-left">
          <thead className="border-b border-ink/40 text-sm">
            <tr><th className="py-1 pr-3 font-semibold">Medicine</th><th className="py-1 font-semibold">Dose and frequency</th></tr>
          </thead>
          <tbody>
            {meds.map((m) => (
              <tr key={m.medication_id} className="border-b border-line">
                <td className="py-1 pr-3">{m.name}</td>
                <td className="py-1">{dose(m)}</td>
              </tr>
            ))}
            {p.unscorable.map((u) => (
              <tr key={u.medication_id} className="border-b border-line">
                <td className="py-1 pr-3">{u.name}</td>
                <td className="py-1 text-ink-soft">not assessed by the model</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="break-inside-avoid">
        <h2 className="text-lg font-bold">All medicine pairs scored</h2>
        <table className="mt-2 w-full text-left text-sm">
          <thead className="border-b border-ink/40">
            <tr>
              <th className="py-1 pr-3 font-semibold">Pair</th>
              <th className="py-1 pr-3 font-semibold">Score / 10</th>
              <th className="py-1 pr-3 font-semibold">Tier</th>
              <th className="py-1 font-semibold">Alert</th>
            </tr>
          </thead>
          <tbody>
            {pairs.map((x) => (
              <tr key={x.position} className="border-b border-line">
                <td className="py-1 pr-3">{medName(x, "a")} + {medName(x, "b")}</td>
                <td className="py-1 pr-3">{x.risk_score.toFixed(1)}</td>
                <td className="py-1 pr-3">{TIER_LABEL[x.risk_tier]}</td>
                <td className="py-1">{x.alert ? "Yes" : "No"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="break-inside-avoid">
        <h2 className="text-lg font-bold">Results and history the model used</h2>
        <table className="mt-2 w-full text-left text-sm">
          <thead className="border-b border-ink/40">
            <tr>
              <th className="py-1 pr-3 font-semibold">Test</th>
              <th className="py-1 pr-3 font-semibold">Value</th>
              <th className="py-1 pr-3 font-semibold">Date</th>
              <th className="py-1 font-semibold">Source</th>
            </tr>
          </thead>
          <tbody>
            {p.labs_used.map((l) => (
              <tr key={l.feature} className="border-b border-line">
                <td className="py-1 pr-3">{l.label}</td>
                <td className="py-1 pr-3">{l.value !== null ? `${l.value} ${l.unit}` : "not on file"}</td>
                <td className="py-1 pr-3">{formatDate(l.measured_at)}</td>
                <td className="py-1">{l.source ? SOURCE_LABEL[l.source] : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-2">
          <span className="font-semibold">Conditions: </span>
          {p.patient_inputs.conditions.length ? p.patient_inputs.conditions.map(label).join(", ") : "none of the model's listed conditions"}
          .{" "}
          <span className="font-semibold">Allergies: </span>
          {p.patient_inputs.allergies.length ? p.patient_inputs.allergies.map(label).join(", ") : "none of the model's listed allergies"}.
        </p>
      </section>

      <footer className="border-t border-line pt-2 text-xs text-ink-soft">
        Model {p.model_version} (XGBoost with isotonic calibration).
      </footer>
    </div>
  );
}
