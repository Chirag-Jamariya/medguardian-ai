"use client";

import Link from "next/link";
import type { ModelInfo, PredictionSummary, Readiness, ReportSummary } from "@/lib/api";
import { formatDate, formatDateTime, REPORT_STATUS } from "@/lib/format";
import { useApi } from "@/lib/use-api";
import { useSession } from "@/components/session";
import { RiskRuler } from "@/components/risk-ruler";
import { Notice, SourceChip, Spinner, TierBadge } from "@/components/ui";

export default function Overview() {
  const { me } = useSession();
  const reports = useApi<ReportSummary[]>("/reports");
  const predictions = useApi<PredictionSummary[]>("/predictions");
  const readiness = useApi<Readiness>("/predictions/readiness");
  const info = useApi<ModelInfo>("/model/info");

  const name = me.patient?.display_name?.split(" ")[0];
  const latestReport = reports.data?.[0];
  const latestPrediction = predictions.data?.[0];
  const blocking = readiness.data?.issues.filter((i) => i.blocking) ?? [];

  return (
    <div className="space-y-10">
      <section className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="page-title">{name ? `Hello, ${name}` : "Your overview"}</h1>
          <p className="mt-1 text-ink-soft">
            {reports.data?.length
              ? `${reports.data.length} report${reports.data.length === 1 ? "" : "s"} on file.`
              : "Start by uploading a blood or lab report."}
          </p>
        </div>
        <Link href="/reports/upload" className="btn-primary">Upload new report</Link>
      </section>

      {me.patient && !me.patient.history_confirmed_at && (
        <Notice tone="warn" title="Confirm your health history">
          The model needs to know which of its listed conditions and allergies apply to you.{" "}
          <Link href="/health" className="font-semibold text-action underline">Review the checklist</Link>
        </Notice>
      )}

      <section aria-labelledby="latest-pred" className="panel p-6">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 id="latest-pred" className="section-title">Latest interaction assessment</h2>
          {latestPrediction && (
            <span className="text-sm text-ink-soft">{formatDateTime(latestPrediction.created_at)}</span>
          )}
        </div>
        {predictions.loading ? (
          <div className="mt-4"><Spinner label="Loading" /></div>
        ) : latestPrediction && latestPrediction.max_risk_score !== null && latestPrediction.max_risk_tier ? (
          <div className="mt-4 grid gap-6 md:grid-cols-[1fr_16rem] md:items-center">
            {info.data && <RiskRuler score={latestPrediction.max_risk_score} threshold={info.data.decision_threshold} />}
            <div className="space-y-1">
              <TierBadge tier={latestPrediction.max_risk_tier} />
              <p className="text-sm text-ink-soft">
                Highest-scoring of {latestPrediction.pairs_scored} medication pair
                {latestPrediction.pairs_scored === 1 ? "" : "s"}.{" "}
                {latestPrediction.any_alert ? "At least one pair is above the alert threshold." : "No pair is above the alert threshold."}
              </p>
              <Link href={`/predictions/${latestPrediction.id}`} className="btn-quiet -ml-2">See full assessment</Link>
            </div>
          </div>
        ) : (
          <div className="mt-4 space-y-3 text-ink-soft">
            <p>No assessment yet.</p>
            {blocking.length > 0 && (
              <ul className="list-disc space-y-1 pl-5 text-sm">
                {blocking.map((i) => <li key={i.code}>{i.message}</li>)}
              </ul>
            )}
          </div>
        )}
      </section>

      <div className="grid gap-8 lg:grid-cols-2">
        <section aria-labelledby="latest-report">
          <div className="flex items-baseline justify-between">
            <h2 id="latest-report" className="section-title">Latest report</h2>
            <Link href="/reports" className="btn-quiet">All reports</Link>
          </div>
          {latestReport ? (
            <Link href={`/reports/${latestReport.id}`} className="panel mt-3 block p-4 hover:border-ink-soft">
              <p className="font-semibold">{latestReport.original_filename}</p>
              <p className="mt-1 text-sm text-ink-soft">
                Uploaded {formatDate(latestReport.uploaded_at)}
                {latestReport.report_date && `, dated ${formatDate(latestReport.report_date)}`}
              </p>
              <p className="mt-2 text-sm">
                <span className="font-semibold">{REPORT_STATUS[latestReport.status]}</span>
                {latestReport.status === "verified" && ` · ${latestReport.measurement_count} values confirmed`}
              </p>
            </Link>
          ) : (
            <p className="mt-3 text-ink-soft">No reports yet.</p>
          )}
        </section>

        <section aria-labelledby="labs-used">
          <div className="flex items-baseline justify-between">
            <h2 id="labs-used" className="section-title">Lab values the model would use</h2>
            <Link href="/health" className="btn-quiet">Trends</Link>
          </div>
          <ul className="panel mt-3 divide-y divide-line">
            {readiness.data?.labs.map((l) => (
              <li key={l.feature} className="flex items-center justify-between gap-3 px-4 py-2.5 text-sm">
                <span>{l.label}</span>
                {l.value !== null ? (
                  <span className="flex items-center gap-2 text-right">
                    <span className="font-semibold">{l.value} {l.unit}</span>
                    <span className="text-ink-soft">{formatDate(l.measured_at)}</span>
                    {l.source && <SourceChip source={l.source} />}
                  </span>
                ) : (
                  <span className="text-ink-soft">Not on file</span>
                )}
              </li>
            ))}
          </ul>
        </section>
      </div>

      {predictions.data && predictions.data.length > 1 && (
        <section aria-labelledby="recent">
          <h2 id="recent" className="section-title">Previous assessments</h2>
          <ul className="panel mt-3 divide-y divide-line">
            {predictions.data.slice(1, 6).map((p) => (
              <li key={p.id}>
                <Link href={`/predictions/${p.id}`} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 hover:bg-paper">
                  <span>{formatDateTime(p.created_at)}</span>
                  <span className="flex items-center gap-4 text-sm">
                    {p.max_risk_tier && <TierBadge tier={p.max_risk_tier} />}
                    <span className="text-ink-soft">highest score {p.max_risk_score?.toFixed(1)} / 10</span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
