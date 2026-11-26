"use client";

import { useState } from "react";
import { api, patch, post, type Medication } from "@/lib/api";
import { dose, formatDate } from "@/lib/format";
import { useApi } from "@/lib/use-api";
import { DrugMatcher } from "@/components/drug-matcher";
import { Notice, SourceChip, Spinner } from "@/components/ui";

interface FormState {
  name: string;
  dose_amount: string;
  dose_unit: string;
  frequency: string;
  start_date: string;
  model_drug_key: string | null;
  candidates: string[];
}

const empty: FormState = { name: "", dose_amount: "", dose_unit: "mg", frequency: "", start_date: "", model_drug_key: null, candidates: [] };

function MedicationForm({
  initial,
  submitLabel,
  onSubmit,
  onCancel,
}: {
  initial: FormState;
  submitLabel: string;
  onSubmit: (f: FormState) => Promise<void>;
  onCancel: () => void;
}) {
  const [f, setF] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function resolve() {
    if (!f.name.trim() || f.model_drug_key) return;
    const r = await api<{ resolved: string | null; candidates: string[] }>(`/medications/resolve?name=${encodeURIComponent(f.name)}`).catch(() => null);
    if (r) setF((s) => ({ ...s, model_drug_key: r.resolved, candidates: r.candidates }));
  }

  return (
    <form
      className="panel space-y-4 p-4"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        try {
          await onSubmit(f);
        } catch (err) {
          setError(err instanceof Error ? err.message : "Saving failed.");
          setBusy(false);
        }
      }}
    >
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-[2fr_0.8fr_0.8fr_1.3fr_1.2fr]">
        <div>
          <label className="label" htmlFor="m-name">Medication</label>
          <input id="m-name" required className="field" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} onBlur={resolve} />
        </div>
        <div>
          <label className="label" htmlFor="m-dose">Dose</label>
          <input id="m-dose" inputMode="decimal" className="field" value={f.dose_amount}
                 onChange={(e) => setF({ ...f, dose_amount: e.target.value.replace(/[^\d.]/g, "") })} />
        </div>
        <div>
          <label className="label" htmlFor="m-unit">Unit</label>
          <input id="m-unit" className="field" value={f.dose_unit} onChange={(e) => setF({ ...f, dose_unit: e.target.value })} />
        </div>
        <div>
          <label className="label" htmlFor="m-freq">How often</label>
          <input id="m-freq" className="field" placeholder="e.g. twice daily" value={f.frequency} onChange={(e) => setF({ ...f, frequency: e.target.value })} />
        </div>
        <div>
          <label className="label" htmlFor="m-start">Started</label>
          <input id="m-start" type="date" max={new Date().toISOString().slice(0, 10)} className="field" value={f.start_date}
                 onChange={(e) => setF({ ...f, start_date: e.target.value })} />
        </div>
      </div>
      <div className="max-w-md">
        <DrugMatcher value={f.model_drug_key} candidates={f.candidates} onChange={(v) => setF({ ...f, model_drug_key: v })} />
        {!f.model_drug_key && f.name && (
          <p className="mt-1 text-sm text-ink-soft">Without a match this medicine is saved, but pairs with it cannot be scored.</p>
        )}
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      <div className="flex gap-3">
        <button className="btn-primary" disabled={busy}>{busy ? "Saving…" : submitLabel}</button>
        <button type="button" className="btn-secondary" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

const toBody = (f: FormState) => ({
  name: f.name,
  model_drug_key: f.model_drug_key,
  dose_amount: f.dose_amount ? Number(f.dose_amount) : null,
  dose_unit: f.dose_unit || null,
  frequency: f.frequency || null,
  start_date: f.start_date || null,
});

export default function MedicationsPage() {
  const all = useApi<Medication[]>("/medications?include_history=true");
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  if (!all.data) return all.error ? <Notice tone="error">{all.error}</Notice> : <Spinner label="Loading medications" />;
  const active = all.data.filter((m) => !m.end_date);
  const past = all.data.filter((m) => m.end_date);

  async function stop(m: Medication, reason: "discontinued" | "entered_in_error") {
    await post(`/medications/${m.id}/discontinue`, { reason });
    setMessage(reason === "discontinued" ? `${m.name} marked as stopped.` : `${m.name} removed as entered in error.`);
    all.reload();
  }

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="page-title">Medications</h1>
          <p className="mt-1 max-w-2xl text-ink-soft">
            Your current list is what the model pairs up. Changes never erase history: a correction replaces the old entry,
            and stopped medicines stay listed below.
          </p>
        </div>
        {!adding && <button className="btn-primary" onClick={() => setAdding(true)}>Add a medication</button>}
      </div>

      {message && <Notice tone="success">{message}</Notice>}
      {adding && (
        <MedicationForm
          initial={empty}
          submitLabel="Add medication"
          onCancel={() => setAdding(false)}
          onSubmit={async (f) => {
            await post("/medications", toBody(f));
            setAdding(false);
            setMessage(`${f.name} added.`);
            all.reload();
          }}
        />
      )}

      <section className="space-y-3">
        <h2 className="section-title">Taking now ({active.length})</h2>
        {active.length === 0 && <p className="text-ink-soft">No current medications. Add them here or when reviewing a report.</p>}
        <ul className="space-y-3">
          {active.map((m) =>
            editing === m.id ? (
              <li key={m.id}>
                <MedicationForm
                  initial={{
                    name: m.name,
                    dose_amount: m.dose_amount?.toString() ?? "",
                    dose_unit: m.dose_unit ?? "",
                    frequency: m.frequency ?? "",
                    start_date: m.start_date,
                    model_drug_key: m.model_drug_key,
                    candidates: m.model_drug_key ? [m.model_drug_key] : [],
                  }}
                  submitLabel="Save correction"
                  onCancel={() => setEditing(null)}
                  onSubmit={async (f) => {
                    await patch(`/medications/${m.id}`, toBody(f));
                    setEditing(null);
                    setMessage(`${f.name} corrected.`);
                    all.reload();
                  }}
                />
              </li>
            ) : (
              <li key={m.id} className="panel flex flex-wrap items-center justify-between gap-3 p-4">
                <div className="min-w-0">
                  <p className="font-semibold">{m.name}</p>
                  <p className="text-sm text-ink-soft">{dose(m)} · since {formatDate(m.start_date)}</p>
                  <p className="mt-1 text-sm">
                    {m.model_drug_key ? (
                      <>Model match: <span className="font-semibold">{m.model_drug_key}</span></>
                    ) : (
                      <span className="text-[#7a6200]">No model match. Edit to choose one, or it will not be scored.</span>
                    )}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <SourceChip source={m.source} />
                  <button className="btn-secondary text-sm" onClick={() => setEditing(m.id)}>Correct</button>
                  <button className="btn-secondary text-sm" onClick={() => stop(m, "discontinued")}>I stopped taking this</button>
                  <button className="btn-quiet text-sm text-danger" onClick={() => stop(m, "entered_in_error")}>Entered by mistake</button>
                </div>
              </li>
            ),
          )}
        </ul>
      </section>

      {past.length > 0 && (
        <section className="space-y-3">
          <h2 className="section-title">History</h2>
          <div className="panel overflow-x-auto">
            <table className="w-full min-w-[36rem] text-left text-[15px]">
              <thead className="border-b border-line text-sm text-ink-soft">
                <tr>
                  <th className="px-4 py-2 font-semibold">Medication</th>
                  <th className="px-4 py-2 font-semibold">Dose</th>
                  <th className="px-4 py-2 font-semibold">From</th>
                  <th className="px-4 py-2 font-semibold">To</th>
                  <th className="px-4 py-2 font-semibold">Why it ended</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {past.map((m) => (
                  <tr key={m.id}>
                    <td className="px-4 py-2">{m.name}</td>
                    <td className="px-4 py-2">{dose(m)}</td>
                    <td className="px-4 py-2">{formatDate(m.start_date)}</td>
                    <td className="px-4 py-2">{formatDate(m.end_date)}</td>
                    <td className="px-4 py-2">
                      {m.end_reason === "corrected" ? "Replaced by a correction" : m.end_reason === "entered_in_error" ? "Entered by mistake" : "Stopped"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
