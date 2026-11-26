"use client";

import { useMemo, useState } from "react";
import {
  ApiError,
  api,
  post,
  type ChecklistItem,
  type Draft,
  type Medication,
  type ModelInfo,
  type Readiness,
} from "@/lib/api";
import { labSource as labSourceOf, medSource as medSourceOf, numOrNull } from "@/lib/provenance";
import { checklistBody, checklistComplete, checklistFrom, ConditionChecklist } from "./condition-checklist";
import { DrugMatcher } from "./drug-matcher";
import { Notice, SourceChip } from "./ui";

interface LabRow {
  key: string;
  extracted_index: number | null;
  original: { test_name: string; value: string; unit: string | null; reference_range: string | null } | null;
  test_name: string;
  value: string;
  unit: string;
  reference_range: string;
  measured_at: string;
  model_feature: string;
  include: boolean;
  hint: string | null;
  warning: string | null;
  found_in_source: boolean;
}

interface MedRow {
  key: string;
  existing_medication_id: string | null;
  extracted_index: number | null;
  original: { name: string; dose_amount: number | null; dose_unit: string | null; frequency: string | null } | null;
  name: string;
  dose_amount: string;
  dose_unit: string;
  frequency: string;
  model_drug_key: string | null;
  candidates: string[];
  found_in_source: boolean;
}

interface FindingRow {
  key: string;
  extracted_index: number | null;
  original: string | null;
  description: string;
  model_key: string;
  include: boolean;
}

type FieldError = { section: string; index: number; message: string };

let seq = 0;
const k = () => `r${++seq}`;
const blank = (v: string | null | undefined) => v ?? "";
const labSource = (r: LabRow) => labSourceOf(r, r.original);
const medSource = (r: MedRow) => medSourceOf(r, r.original);

export function ReviewForm({
  reportId,
  draft,
  activeMedications,
  modelLabs,
  conditionOptions,
  allergyOptions,
  onConfirmed,
}: {
  reportId: string;
  draft: Draft | null;
  activeMedications: Medication[];
  modelLabs: ModelInfo["labs"];
  conditionOptions: ChecklistItem[];
  allergyOptions: ChecklistItem[];
  onConfirmed: (readiness: Readiness) => void;
}) {
  const [reportDate, setReportDate] = useState(blank(draft?.report_date));
  const [specimenDate, setSpecimenDate] = useState(blank(draft?.specimen_date));
  const [labs, setLabs] = useState<LabRow[]>(() =>
    (draft?.labs ?? []).map((l) => ({
      key: k(),
      extracted_index: l.index,
      original: { test_name: l.test_name, value: l.value, unit: l.unit, reference_range: l.reference_range },
      test_name: l.test_name,
      value: l.value,
      unit: blank(l.unit),
      reference_range: blank(l.reference_range),
      measured_at: "",
      model_feature: blank(l.suggested_feature),
      include: true,
      hint: l.suggestion_note ?? l.normalized_preview.note,
      warning: l.normalized_preview.error ?? l.normalized_preview.warning,
      found_in_source: l.found_in_source,
    })),
  );
  const blankMed = (): MedRow => ({ key: k(), existing_medication_id: null, extracted_index: null, original: null, name: "", dose_amount: "", dose_unit: "mg", frequency: "", model_drug_key: null, candidates: [], found_in_source: true });
  const [meds, setMeds] = useState<MedRow[]>(() => {
    const rows: MedRow[] = [
    ...activeMedications.map((m) => ({
      key: k(),
      existing_medication_id: m.id,
      extracted_index: null,
      original: null,
      name: m.name,
      dose_amount: m.dose_amount?.toString() ?? "",
      dose_unit: blank(m.dose_unit),
      frequency: blank(m.frequency),
      model_drug_key: m.model_drug_key,
      candidates: m.model_drug_key ? [m.model_drug_key] : [],
      found_in_source: true,
    })),
    ...(draft?.medications ?? []).map((m) => ({
      key: k(),
      existing_medication_id: null,
      extracted_index: m.index,
      original: { name: m.name, dose_amount: m.dose_amount, dose_unit: m.dose_unit, frequency: m.frequency },
      name: m.name,
      dose_amount: m.dose_amount?.toString() ?? "",
      dose_unit: blank(m.dose_unit),
      frequency: blank(m.frequency),
      model_drug_key: m.resolved_key,
      candidates: m.candidates,
      found_in_source: m.found_in_source,
    })),
    ];
    return rows.length ? rows : [blankMed()];
  });
  const findingRows = (items: Draft["diagnoses"] | undefined): FindingRow[] =>
    (items ?? []).map((d) => ({
      key: k(),
      extracted_index: d.index,
      original: d.description,
      description: d.description,
      model_key: blank(d.suggested_key),
      include: true,
    }));
  const [diagnoses] = useState<FindingRow[]>(() => findingRows(draft?.diagnoses));
  const [allergies] = useState<FindingRow[]>(() => findingRows(draft?.allergies));
  const reportKeys = new Set([...diagnoses, ...allergies].map((d) => d.model_key).filter(Boolean));
  const [checklist, setChecklist] = useState(() => checklistFrom(conditionOptions, allergyOptions, [...reportKeys]));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const updateLab = (key: string, patch: Partial<LabRow>) =>
    setLabs((rows) => rows.map((r) => (r.key === key ? { ...r, ...patch } : r)));
  const updateMed = (key: string, patch: Partial<MedRow>) =>
    setMeds((rows) => rows.map((r) => (r.key === key ? { ...r, ...patch } : r)));

  async function resolveName(row: MedRow) {
    if (!row.name.trim() || row.model_drug_key) return;
    const r = await api<{ resolved: string | null; candidates: string[] }>(
      `/medications/resolve?name=${encodeURIComponent(row.name)}`,
    ).catch(() => null);
    if (r) updateMed(row.key, { candidates: r.candidates, model_drug_key: r.resolved });
  }

  const missing = useMemo(() => {
    const out: { text: string; blocking: boolean }[] = [];
    const matched = new Set(meds.map((m) => m.model_drug_key).filter(Boolean));
    if (matched.size < 2)
      out.push({ text: "An assessment needs at least two medications matched to the model's drug list.", blocking: false });
    for (const m of meds) if (!m.model_drug_key && m.name) out.push({ text: `"${m.name}" has no model match, so it cannot be scored.`, blocking: false });
    if (!checklistComplete(checklist))
      out.push({ text: "Tick the conditions and allergies that apply to you, or confirm that none apply.", blocking: true });
    const fallbackDate = specimenDate || reportDate;
    for (const l of labs)
      if (l.include && !l.measured_at && !fallbackDate)
        out.push({ text: `Add the test date for ${l.test_name || "a lab value"}, or the report/specimen date above.`, blocking: true });
    const inReport = new Set(labs.filter((l) => l.include && l.model_feature).map((l) => l.model_feature));
    const absent = modelLabs.filter((m) => !inReport.has(m.key)).map((m) => m.label);
    if (absent.length)
      out.push({
        text: `Not in this report: ${absent.join(", ")}. Your latest earlier value will be used, or the model's "not tested" default if you have none.`,
        blocking: false,
      });
    return out;
  }, [meds, labs, reportDate, specimenDate, modelLabs, checklist]);

  async function submit() {
    setBusy(true);
    setErrors({});
    setFormError(null);
    const includedLabs = labs.filter((l) => l.include);
    const ticked = new Set([...checklist.conditions, ...checklist.allergies]);
    const includedDx = diagnoses.filter((d) => !d.model_key || ticked.has(d.model_key));
    const includedAl = allergies.filter((d) => !d.model_key || ticked.has(d.model_key));
    const body = {
      report_date: reportDate || null,
      specimen_date: specimenDate || null,
      labs: includedLabs.map((l) => ({
        extracted_index: labSource(l) === "manual" ? null : l.extracted_index,
        test_name: l.test_name,
        value: l.value,
        unit: l.unit || null,
        reference_range: l.reference_range || null,
        measured_at: l.measured_at || null,
        model_feature: l.model_feature || null,
      })),
      medications: meds.filter((m) => m.name.trim()).map((m) => ({
        existing_medication_id: m.existing_medication_id,
        extracted_index: m.extracted_index,
        name: m.name,
        model_drug_key: m.model_drug_key,
        dose_amount: numOrNull(m.dose_amount),
        dose_unit: m.dose_unit || null,
        frequency: m.frequency || null,
      })),
      diagnoses: includedDx.map((d) => ({ extracted_index: d.extracted_index, description: d.description, model_key: d.model_key || null })),
      allergies: includedAl.map((d) => ({ extracted_index: d.extracted_index, description: d.description, model_key: d.model_key || null })),
      checklist: checklistBody(checklist),
    };
    try {
      const res = await post<{ readiness: Readiness }>(`/reports/${reportId}/confirm`, body);
      onConfirmed(res.readiness);
    } catch (e) {
      setBusy(false);
      if (e instanceof ApiError && e.detail && typeof e.detail === "object" && "errors" in e.detail) {
        const rows: Record<string, { key: string }[]> = { labs: includedLabs, medications: meds.filter((m) => m.name.trim()), diagnoses: includedDx, allergies: includedAl };
        const map: Record<string, string> = {};
        for (const fe of (e.detail as { errors: FieldError[] }).errors) {
          const row = rows[fe.section]?.[fe.index];
          if (row) map[row.key] = fe.message;
        }
        setErrors(map);
        setFormError("Some items need fixing before they can be saved. They are marked below.");
      } else {
        setFormError(e instanceof Error ? e.message : "Saving failed.");
      }
    }
  }

  const medBlocking = meds.some((m) => !m.name.trim() && (m.dose_amount || m.frequency || m.model_drug_key));
  const blocking = missing.some((m) => m.blocking) || medBlocking;

  const ocr = draft?.ocr;
  const verified = !!ocr?.verified_with_images;
  return (
    <div className="space-y-10">
      {ocr && (
        <section aria-labelledby="ocr-check" className="panel space-y-3 p-5">
          <h2 id="ocr-check" className="section-title">How this scan was read</h2>
          <p className="text-[15px] text-ink-soft">
            Text was recognised on the MedGuardian server with Tesseract OCR
            {ocr.mean_confidence !== null && <> (average word confidence {Math.round(ocr.mean_confidence)}%)</>}.
            {verified ? (
              <>
                {" "}{ocr.redacted_lines > 0 ? `${ocr.redacted_lines} line${ocr.redacted_lines === 1 ? "" : "s"} with personal details ${ocr.redacted_lines === 1 ? "was" : "were"} blacked out, then the` : "The"}{" "}
                page image{ocr.pages === 1 ? "" : "s"} and the OCR text were sent to Gemini to check the OCR against the image.
              </>
            ) : (
              " The page images were not checked by Gemini, so compare every value with your report."
            )}
          </p>
          {verified &&
            (ocr.corrections.length === 0 ? (
              <p className="text-[15px]">Gemini found no OCR errors.</p>
            ) : (
              <div>
                <p className="text-[15px] font-semibold">
                  Gemini corrected {ocr.corrections.length} OCR reading{ocr.corrections.length === 1 ? "" : "s"}. The values below
                  use the corrected readings:
                </p>
                <ul className="mt-2 space-y-1 text-[15px]">
                  {ocr.corrections.map((c, i) => (
                    <li key={i} className="flex flex-wrap items-baseline gap-2">
                      <span className="text-ink-soft line-through decoration-danger/60">{c.ocr_text}</span>
                      <span aria-hidden className="text-ink-soft">→</span>
                      <span className="sr-only">corrected to</span>
                      <span className="font-semibold">{c.image_text}</span>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
        </section>
      )}
      {draft && draft.notes.length > 0 && (
        <Notice tone="warn" title="The reader flagged parts of this report">
          <ul className="list-disc pl-5">{draft.notes.map((n) => <li key={n}>{n}</li>)}</ul>
        </Notice>
      )}

      <section aria-labelledby="dates" className="space-y-3">
        <h2 id="dates" className="section-title">Dates</h2>
        <div className="grid max-w-lg gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="specimen" className="label">Sample collected</label>
            <input id="specimen" type="date" className="field" value={specimenDate} onChange={(e) => setSpecimenDate(e.target.value)} />
          </div>
          <div>
            <label htmlFor="rdate" className="label">Report date</label>
            <input id="rdate" type="date" className="field" value={reportDate} onChange={(e) => setReportDate(e.target.value)} />
          </div>
        </div>
        <p className="text-sm text-ink-soft">Lab values without their own date use the collection date, then the report date.</p>
      </section>

      <section aria-labelledby="labs" className="space-y-3">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 id="labs" className="section-title">Lab values</h2>
          <button
            type="button"
            className="btn-secondary text-sm"
            onClick={() =>
              setLabs((r) => [...r, { key: k(), extracted_index: null, original: null, test_name: "", value: "", unit: "", reference_range: "", measured_at: "", model_feature: "", include: true, hint: null, warning: null, found_in_source: true }])
            }
          >
            Add a lab value
          </button>
        </div>
        {labs.length === 0 && <p className="text-ink-soft">No lab values were found. Add them by hand if the report has any.</p>}
        <ul className="space-y-3">
          {labs.map((l) => (
            <li key={l.key} className={`panel p-4 ${l.include ? "" : "opacity-60"} ${errors[l.key] ? "border-danger" : ""}`}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <label className="flex items-center gap-2 text-sm font-semibold">
                  <input type="checkbox" checked={l.include} onChange={(e) => updateLab(l.key, { include: e.target.checked })} className="h-4 w-4" />
                  Save this value
                </label>
                <SourceChip source={labSource(l)} />
              </div>
              <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-[2fr_1fr_1fr_1.2fr_1.2fr]">
                <div>
                  <label className="mb-1 block text-xs font-semibold text-ink-soft" htmlFor={`${l.key}-n`}>Test</label>
                  <input id={`${l.key}-n`} className="field py-1.5 text-sm" value={l.test_name} onChange={(e) => updateLab(l.key, { test_name: e.target.value })} />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-ink-soft" htmlFor={`${l.key}-v`}>Result</label>
                  <input id={`${l.key}-v`} className="field py-1.5 text-sm" value={l.value} onChange={(e) => updateLab(l.key, { value: e.target.value })} />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-ink-soft" htmlFor={`${l.key}-u`}>Unit</label>
                  <input id={`${l.key}-u`} className="field py-1.5 text-sm" value={l.unit} onChange={(e) => updateLab(l.key, { unit: e.target.value })} />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-ink-soft" htmlFor={`${l.key}-r`}>Normal range</label>
                  <input id={`${l.key}-r`} className="field py-1.5 text-sm" value={l.reference_range} onChange={(e) => updateLab(l.key, { reference_range: e.target.value })} />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-ink-soft" htmlFor={`${l.key}-d`}>Test date</label>
                  <input id={`${l.key}-d`} type="date" className="field py-1.5 text-sm" value={l.measured_at} onChange={(e) => updateLab(l.key, { measured_at: e.target.value })} />
                </div>
              </div>
              <div className="mt-3 max-w-md">
                <label className="mb-1 block text-xs font-semibold text-ink-soft" htmlFor={`${l.key}-f`}>Used by the model as</label>
                <select id={`${l.key}-f`} className="field py-1.5 text-sm" value={l.model_feature} onChange={(e) => updateLab(l.key, { model_feature: e.target.value })}>
                  <option value="">Not a model input (saved for your records)</option>
                  {modelLabs.map((m) => (
                    <option key={m.key} value={m.key}>{m.label} ({m.unit})</option>
                  ))}
                </select>
              </div>
              <div className="mt-2 space-y-1 text-sm">
                {!l.found_in_source &&
                  (verified ? (
                    <p className="text-src-corrected">OCR read this differently; this is what Gemini read from the page image. Check it against your report.</p>
                  ) : (
                    <p className="text-danger">This value was not found word-for-word in the document. Check it against your report.</p>
                  ))}
                {l.hint && <p className="text-ink-soft">{l.hint}</p>}
                {l.warning && <p className="text-[#7a6200]">{l.warning}</p>}
                {errors[l.key] && <p className="font-semibold text-danger">{errors[l.key]}</p>}
              </div>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="meds" className="space-y-3">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div>
            <h2 id="meds" className="section-title">Medications you take now</h2>
            <p className="mt-1 max-w-2xl text-sm text-ink-soft">
              Blood reports usually do not list medicines, so enter every medicine you take now, including ones bought
              without a prescription. Remove anything you have stopped; it stays in your history as stopped.
            </p>
            {draft && draft.medications.length > 0 && (
              <p className="mt-1 text-sm text-src-extracted">This report also listed {draft.medications.length} medicine{draft.medications.length === 1 ? "" : "s"}; check them below.</p>
            )}
          </div>
          <button
            type="button"
            className="btn-secondary text-sm"
            onClick={() => setMeds((r) => [...r, blankMed()])}
          >
            Add a medication
          </button>
        </div>
        {meds.length === 0 && <p className="text-ink-soft">No medications yet.</p>}
        <ul className="space-y-3">
          {meds.map((m) => {
            const src = medSource(m);
            return (
              <li key={m.key} className={`panel p-4 ${errors[m.key] ? "border-danger" : ""}`}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  {src === "existing" ? (
                    <span className="text-xs font-semibold text-ink-soft">Already on your list</span>
                  ) : (
                    <SourceChip source={src} />
                  )}
                  <button type="button" className="btn-quiet text-sm text-danger" onClick={() => setMeds((r) => r.filter((x) => x.key !== m.key))}>
                    {src === "existing" ? "I no longer take this" : "Remove"}
                  </button>
                </div>
                <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-[2fr_0.8fr_0.8fr_1.4fr]">
                  <div>
                    <label className="mb-1 block text-xs font-semibold text-ink-soft" htmlFor={`${m.key}-n`}>Medication</label>
                    <input id={`${m.key}-n`} className="field py-1.5 text-sm" value={m.name} placeholder="e.g. Warfarin 5 mg"
                           onChange={(e) => updateMed(m.key, { name: e.target.value })} onBlur={() => resolveName(m)} />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-semibold text-ink-soft" htmlFor={`${m.key}-d`}>Dose</label>
                    <input id={`${m.key}-d`} inputMode="decimal" className="field py-1.5 text-sm" value={m.dose_amount}
                           onChange={(e) => updateMed(m.key, { dose_amount: e.target.value.replace(/[^\d.]/g, "") })} />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-semibold text-ink-soft" htmlFor={`${m.key}-u`}>Unit</label>
                    <input id={`${m.key}-u`} className="field py-1.5 text-sm" value={m.dose_unit} onChange={(e) => updateMed(m.key, { dose_unit: e.target.value })} />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-semibold text-ink-soft" htmlFor={`${m.key}-f`}>How often</label>
                    <input id={`${m.key}-f`} className="field py-1.5 text-sm" placeholder="e.g. once daily" value={m.frequency}
                           onChange={(e) => updateMed(m.key, { frequency: e.target.value })} />
                  </div>
                </div>
                <div className="mt-3 max-w-md">
                  <DrugMatcher value={m.model_drug_key} candidates={m.candidates} onChange={(v) => updateMed(m.key, { model_drug_key: v })} />
                </div>
                {!m.found_in_source && (
                  <p className={`mt-2 text-sm ${verified ? "text-src-corrected" : "text-danger"}`}>
                    {verified ? "OCR read this name differently; this is what Gemini read from the image. Check it." : "This name was not found in the document text. Check it."}
                  </p>
                )}
                {errors[m.key] && <p className="mt-2 text-sm font-semibold text-danger">{errors[m.key]}</p>}
              </li>
            );
          })}
        </ul>
      </section>

      <section aria-labelledby="conditions" className="space-y-3">
        <div>
          <h2 id="conditions" className="section-title">Your conditions and allergies</h2>
          <p className="mt-1 max-w-2xl text-sm text-ink-soft">
            The model only knows the items below, and treats anything unticked as not applying to you. Check this list
            with every report, since a new diagnosis changes the assessment.
          </p>
        </div>
        {(diagnoses.length > 0 || allergies.length > 0) && (
          <p className="text-sm">
            <span className="font-semibold">Printed on this report: </span>
            {[...diagnoses, ...allergies].map((d) => d.description).join(", ")}.
            {[...diagnoses, ...allergies].some((d) => !d.model_key) && (
              <span className="text-ink-soft"> Items the model does not know are saved for your records only.</span>
            )}
          </p>
        )}
        <div className="panel p-4">
          <ConditionChecklist conditions={conditionOptions} allergies={allergyOptions} value={checklist} onChange={setChecklist}
                              fromReport={reportKeys as Set<string>} />
        </div>
      </section>

      <section aria-labelledby="check" className="panel space-y-3 p-5">
        <h2 id="check" className="section-title">Before you confirm</h2>
        {missing.length === 0 ? (
          <p className="text-ink-soft">Everything the model needs is here.</p>
        ) : (
          <ul className="space-y-1.5 text-[15px]">
            {missing.map((m) => (
              <li key={m.text} className="flex gap-2">
                <span aria-hidden className={`mt-2 h-2 w-2 shrink-0 rounded-full ${m.blocking ? "bg-danger" : "bg-[#b08d00]"}`} />
                <span>{m.blocking && <span className="font-semibold">Required: </span>}{m.text}</span>
              </li>
            ))}
          </ul>
        )}
        {medBlocking && <p className="text-danger">Every medication needs a name.</p>}
        {formError && <Notice tone="error">{formError}</Notice>}
        <button type="button" className="btn-primary" disabled={busy || blocking} onClick={submit}>
          {busy ? "Saving…" : "Confirm and save"}
        </button>
      </section>
    </div>
  );
}
