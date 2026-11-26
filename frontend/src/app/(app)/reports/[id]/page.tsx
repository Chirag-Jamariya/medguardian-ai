"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  post,
  type ClinicalHistory,
  type Medication,
  type ModelInfo,
  type PredictionDetail,
  type Readiness,
  type ReportDetail,
} from "@/lib/api";
import { dose, formatDate, formatDateTime, REPORT_STATUS } from "@/lib/format";
import { useApi } from "@/lib/use-api";
import { ReviewForm } from "@/components/review-form";
import { Notice, SourceChip, Spinner, TierBadge } from "@/components/ui";

type ReportStatusT = { id: string; status: ReportDetail["status"]; failure_code: string | null; failure_message: string | null };

function RunAssessment({ reportId, readiness }: { reportId: string; readiness: Readiness | null }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!readiness) return null;
  const blocking = readiness.issues.filter((i) => i.blocking);
  const notes = readiness.issues.filter((i) => !i.blocking);

  async function run() {
    setBusy(true);
    setError(null);
    try {
      const p = await post<PredictionDetail>("/predict", { report_id: reportId });
      router.push(`/predictions/${p.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The assessment could not be run.");
      setBusy(false);
    }
  }

  return (
    <section className="panel space-y-3 p-5">
      <h2 className="section-title">Interaction assessment</h2>
      {blocking.length > 0 ? (
        <>
          <p>Before an assessment can run:</p>
          <ul className="list-disc space-y-1 pl-5">
            {blocking.map((i) => <li key={i.code}>{i.message}</li>)}
          </ul>
          <div className="flex flex-wrap gap-3">
            {blocking.some((i) => i.code === "history_unconfirmed") && <Link href="/health" className="btn-secondary">Review health checklist</Link>}
            {blocking.some((i) => i.code === "too_few_medications") && <Link href="/medications" className="btn-secondary">Update medications</Link>}
          </div>
        </>
      ) : (
        <>
          <p className="text-ink-soft">
            {readiness.pair_count} medication pair{readiness.pair_count === 1 ? "" : "s"} will be scored using your latest confirmed values.
          </p>
          {notes.length > 0 && (
            <ul className="list-disc space-y-1 pl-5 text-sm text-ink-soft">
              {notes.map((i) => <li key={i.message}>{i.message}</li>)}
            </ul>
          )}
          {error && <Notice tone="error">{error}</Notice>}
          <button className="btn-primary" onClick={run} disabled={busy}>{busy ? "Running assessment…" : "Run assessment"}</button>
        </>
      )}
    </section>
  );
}

export default function ReportPage() {
  const { id } = useParams<{ id: string }>();
  const report = useApi<ReportDetail>(`/reports/${id}`);
  const info = useApi<ModelInfo>("/model/info");
  const history = useApi<ClinicalHistory>("/patient/clinical-history");
  const active = useApi<Medication[]>("/medications");
  const [readiness, setReadiness] = useState<Readiness | null>(null);
  const [manual, setManual] = useState(false);
  const status = report.data?.status;
  const reload = report.reload;

  useEffect(() => {
    if (status !== "uploaded" && status !== "processing") return;
    const t = setInterval(async () => {
      const res = await fetch(`/api/reports/${id}/status`, { credentials: "same-origin" });
      if (res.ok) {
        const s = (await res.json()) as ReportStatusT;
        if (s.status !== status) reload();
      }
    }, 2000);
    return () => clearInterval(t);
  }, [status, id, reload]);

  useEffect(() => {
    if (status === "verified") {
      fetch("/api/predictions/readiness", { credentials: "same-origin" }).then(async (r) => r.ok && setReadiness(await r.json()));
    }
  }, [status]);

  if (report.error) return <Notice tone="error" title="This report could not be opened">{report.error}</Notice>;
  if (!report.data || !info.data || !history.data || !active.data) return <Spinner label="Loading report" />;
  const r = report.data;

  async function retry() {
    await post<ReportStatusT>(`/reports/${id}/retry`).catch(() => undefined);
    report.reload();
  }

  return (
    <div className="space-y-8">
      <div>
        <Link href="/reports" className="btn-quiet -ml-2 text-sm">Back to reports</Link>
        <h1 className="page-title mt-1 break-words">{r.original_filename}</h1>
        <p className="mt-1 text-ink-soft">
          Uploaded {formatDateTime(r.uploaded_at)} · {REPORT_STATUS[r.status]}
          {r.text_method && ` · read with ${r.text_method === "ocr" ? "OCR" : "PDF text"}`}
        </p>
        <a href={`/api/reports/${id}/file`} target="_blank" rel="noopener" className="btn-quiet -ml-2 text-sm">Open original file</a>
      </div>

      {(r.status === "uploaded" || r.status === "processing") && (
        <div className="panel p-6">
          <Spinner label={r.status === "uploaded" ? "Waiting to start…" : "Reading your report. This usually takes under a minute."} />
          <ol className="mt-4 list-decimal space-y-1 pl-5 text-sm text-ink-soft">
            <li>Extract the text (OCR for scanned pages)</li>
            <li>Find lab values, medicines and diagnoses</li>
            <li>Prepare them for your review</li>
          </ol>
        </div>
      )}

      {r.status === "failed" && !manual && (
        <Notice tone="error" title="We could not read this report">
          <p>{r.failure_message}</p>
          <div className="mt-3 flex flex-wrap gap-3">
            <button className="btn-secondary" onClick={retry}>Try reading it again</button>
            <button className="btn-secondary" onClick={() => setManual(true)}>Enter the values myself</button>
            <Link href="/reports/upload" className="btn-quiet">Upload a clearer copy</Link>
          </div>
        </Notice>
      )}

      {(r.status === "extracted" || (r.status === "failed" && manual)) && !readiness && (
        <>
          <Notice title="Check what we read">
            Compare each value with your report and correct anything wrong. Values are marked as from the report, corrected by
            you, or entered by you. Nothing is used until you confirm.
          </Notice>
          <ReviewForm
            reportId={r.id}
            draft={r.status === "extracted" ? r.draft : null}
            activeMedications={active.data}
            modelLabs={info.data.labs}
            conditionOptions={history.data.conditions}
            allergyOptions={history.data.allergies}
            onConfirmed={(rd) => {
              setReadiness(rd);
              report.reload();
              window.scrollTo({ top: 0 });
            }}
          />
        </>
      )}

      {r.status === "verified" && (
        <>
          <Notice tone="success" title="Values confirmed">They are saved to your history alongside your earlier reports.</Notice>
          <RunAssessment reportId={r.id} readiness={readiness} />

          <section className="space-y-3">
            <h2 className="section-title">Confirmed lab values</h2>
            {r.labs.length === 0 ? (
              <p className="text-ink-soft">No lab values were saved from this report.</p>
            ) : (
              <div className="panel overflow-x-auto">
                <table className="w-full min-w-[36rem] text-left text-[15px]">
                  <thead className="border-b border-line text-sm text-ink-soft">
                    <tr>
                      <th className="px-4 py-2 font-semibold">Test</th>
                      <th className="px-4 py-2 font-semibold">As reported</th>
                      <th className="px-4 py-2 font-semibold">Model value</th>
                      <th className="px-4 py-2 font-semibold">Date</th>
                      <th className="px-4 py-2 font-semibold">Source</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {r.labs.map((l) => (
                      <tr key={l.id}>
                        <td className="px-4 py-2">{l.test_name}</td>
                        <td className="px-4 py-2">{l.original_value} {l.original_unit}</td>
                        <td className="px-4 py-2">
                          {l.model_feature ? (
                            <span title={l.conversion_note ?? undefined}>
                              {l.normalized_value} {l.normalized_unit}
                              {l.conversion_note && <span className="text-ink-soft"> (converted)</span>}
                            </span>
                          ) : (
                            <span className="text-ink-soft">Not a model input</span>
                          )}
                        </td>
                        <td className="px-4 py-2">{formatDate(l.measured_at)}</td>
                        <td className="px-4 py-2"><SourceChip source={l.source} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {r.medications.length > 0 && (
            <section className="space-y-3">
              <h2 className="section-title">Medications recorded from this report</h2>
              <ul className="panel divide-y divide-line">
                {r.medications.map((m) => (
                  <li key={m.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5">
                    <span>
                      <span className="font-semibold">{m.name}</span> <span className="text-ink-soft">{dose(m)}</span>
                    </span>
                    <SourceChip source={m.source} />
                  </li>
                ))}
              </ul>
            </section>
          )}

          {r.predictions.length > 0 && (
            <section className="space-y-3">
              <h2 className="section-title">Assessments from this report</h2>
              <ul className="panel divide-y divide-line">
                {r.predictions.map((p) => (
                  <li key={p.id}>
                    <Link href={`/predictions/${p.id}`} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 hover:bg-paper">
                      <span>{formatDateTime(p.created_at)}</span>
                      {p.max_risk_tier && <TierBadge tier={p.max_risk_tier} />}
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </div>
  );
}
