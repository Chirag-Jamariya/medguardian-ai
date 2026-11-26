"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { patch, put, type ClinicalHistory, type Lab, type ModelInfo, type Patient } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/format";
import { useApi } from "@/lib/use-api";
import { useSession } from "@/components/session";
import { checklistBody, checklistComplete, checklistFrom, ConditionChecklist } from "@/components/condition-checklist";
import { LabTrend } from "@/components/lab-trend";
import { Notice, SourceChip, Spinner } from "@/components/ui";

function Checklist({ history, onSaved }: { history: ClinicalHistory; onSaved: (h: ClinicalHistory) => void }) {
  const [value, setValue] = useState(() => checklistFrom(history.conditions, history.allergies));
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      onSaved(await put<ClinicalHistory>("/patient/clinical-history", checklistBody(value)));
      setSaved(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Saving failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel space-y-6 p-5 sm:p-6">
      <div>
        <h2 className="section-title">Conditions and allergies the model uses</h2>
        <p className="mt-1 max-w-2xl text-[15px] text-ink-soft">
          The model only knows the items below. Anything left unticked is treated as not applying to you, so tick every one
          that does. Unticking an item recorded from a report keeps it in your record, marked as an error.
        </p>
      </div>
      <ConditionChecklist conditions={history.conditions} allergies={history.allergies} value={value}
                          onChange={(v) => { setValue(v); setSaved(false); }} />
      {(history.other_diagnoses.length > 0 || history.other_allergies.length > 0) && (
        <p className="text-sm text-ink-soft">
          Also on your record but not used by the model: {[...history.other_diagnoses, ...history.other_allergies].join(", ")}.
        </p>
      )}
      {error && <Notice tone="error">{error}</Notice>}
      <div className="flex flex-wrap items-center gap-4">
        <button className="btn-primary" disabled={busy || !checklistComplete(value)} onClick={save}>
          {busy ? "Saving…" : "Confirm this checklist"}
        </button>
        {saved ? (
          <span className="text-src-manual font-semibold">Checklist confirmed.</span>
        ) : !checklistComplete(value) ? (
          <span className="text-sm text-ink-soft">Tick what applies, or confirm that none apply.</span>
        ) : history.history_confirmed_at ? (
          <span className="text-sm text-ink-soft">Last confirmed {formatDateTime(history.history_confirmed_at)}</span>
        ) : (
          <span className="text-sm font-semibold text-[#7a6200]">Not confirmed yet. Assessments need this.</span>
        )}
      </div>
    </section>
  );
}

function Profile({ patient }: { patient: Patient }) {
  const { refresh } = useSession();
  const [f, setF] = useState({ display_name: patient.display_name ?? "", birth_date: patient.birth_date, sex: patient.sex });
  const [msg, setMsg] = useState<string | null>(null);
  return (
    <form
      className="panel space-y-4 p-5"
      onSubmit={async (e) => {
        e.preventDefault();
        try {
          await patch("/patient/profile", f);
          await refresh();
          setMsg("Profile saved.");
        } catch (err) {
          setMsg(err instanceof Error ? err.message : "Saving failed.");
        }
      }}
    >
      <h2 className="section-title">Profile</h2>
      <div className="grid gap-4 sm:grid-cols-3">
        <div>
          <label className="label" htmlFor="p-name">Name</label>
          <input id="p-name" className="field" value={f.display_name} onChange={(e) => setF({ ...f, display_name: e.target.value })} />
        </div>
        <div>
          <label className="label" htmlFor="p-dob">Date of birth</label>
          <input id="p-dob" type="date" required className="field" value={f.birth_date} onChange={(e) => setF({ ...f, birth_date: e.target.value })} />
        </div>
        <div>
          <label className="label" htmlFor="p-sex">Sex in medical record</label>
          <select id="p-sex" className="field" value={f.sex} onChange={(e) => setF({ ...f, sex: e.target.value as "M" | "F" })}>
            <option value="F">Female</option>
            <option value="M">Male</option>
          </select>
        </div>
      </div>
      <div className="flex items-center gap-4">
        <button className="btn-secondary">Save profile</button>
        {msg && <span className="text-sm text-ink-soft" role="status">{msg}</span>}
      </div>
    </form>
  );
}

function Health() {
  const { me } = useSession();
  const history = useApi<ClinicalHistory>("/patient/clinical-history");
  const labs = useApi<Lab[]>("/patient/labs");
  const info = useApi<ModelInfo>("/model/info");
  const welcome = useSearchParams().has("welcome");

  if (!history.data || !labs.data || !info.data) return <Spinner label="Loading your health history" />;
  const byFeature = (key: string) => labs.data!.filter((l) => l.model_feature === key);
  const other = labs.data.filter((l) => !l.model_feature);

  return (
    <div className="space-y-8">
      <div>
        <h1 className="page-title">Health history</h1>
        <p className="mt-1 text-ink-soft">Everything here is kept across reports, with the date and source of each value.</p>
      </div>
      {welcome && (
        <Notice tone="success" title="Account created">
          Start by ticking any conditions or allergies below that apply to you, then upload a report.
        </Notice>
      )}

      <Checklist history={history.data} onSaved={(h) => history.setData(h)} />

      <section className="space-y-3">
        <h2 className="section-title">Lab values over time</h2>
        <p className="text-sm text-ink-soft">
          Only confirmed values are shown. Each assessment uses the most recent value of each test.
        </p>
        <div className="grid gap-4 md:grid-cols-2">
          {info.data.labs.map((l) => {
            const pts = byFeature(l.key);
            return pts.length ? (
              <LabTrend key={l.key} title={l.label} unit={l.unit} points={pts} />
            ) : (
              <div key={l.key} className="panel p-4">
                <p className="font-semibold">{l.label}</p>
                <p className="mt-1 text-sm text-ink-soft">No confirmed values yet.</p>
              </div>
            );
          })}
        </div>
      </section>

      <section className="space-y-3">
        <h2 className="section-title">All confirmed lab values</h2>
        {labs.data.length === 0 ? (
          <p className="text-ink-soft">None yet.</p>
        ) : (
          <div className="panel overflow-x-auto">
            <table className="w-full min-w-[36rem] text-left text-[15px]">
              <thead className="border-b border-line text-sm text-ink-soft">
                <tr>
                  <th className="px-4 py-2 font-semibold">Date</th>
                  <th className="px-4 py-2 font-semibold">Test</th>
                  <th className="px-4 py-2 font-semibold">Result</th>
                  <th className="px-4 py-2 font-semibold">Normal range</th>
                  <th className="px-4 py-2 font-semibold">Source</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {[...labs.data].reverse().map((l) => (
                  <tr key={l.id}>
                    <td className="px-4 py-2 whitespace-nowrap">{formatDate(l.measured_at)}</td>
                    <td className="px-4 py-2">{l.test_name}{!l.model_feature && <span className="text-ink-soft"> (not a model input)</span>}</td>
                    <td className="px-4 py-2">{l.original_value} {l.original_unit}</td>
                    <td className="px-4 py-2">{l.reference_range ?? "—"}</td>
                    <td className="px-4 py-2"><SourceChip source={l.source} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {other.length > 0 && <p className="text-sm text-ink-soft">{other.length} saved value(s) are kept for your records only.</p>}
      </section>

      {me.patient && <Profile patient={me.patient} />}
    </div>
  );
}

export default function HealthPage() {
  return (
    <Suspense fallback={<Spinner label="Loading your health history" />}>
      <Health />
    </Suspense>
  );
}
