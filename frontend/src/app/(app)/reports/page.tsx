"use client";

import Link from "next/link";
import type { ReportSummary } from "@/lib/api";
import { formatDate, REPORT_STATUS } from "@/lib/format";
import { useApi } from "@/lib/use-api";
import { Notice, Spinner } from "@/components/ui";

const STATUS_DOT: Record<string, string> = {
  uploaded: "bg-line",
  processing: "bg-action",
  extracted: "bg-[#b08d00]",
  failed: "bg-danger",
  verified: "bg-src-manual",
};

export default function ReportsPage() {
  const { data, error, loading } = useApi<ReportSummary[]>("/reports");
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="page-title">Reports</h1>
          <p className="mt-1 text-ink-soft">Every report you have uploaded. Nothing is overwritten when you add a new one.</p>
        </div>
        <Link href="/reports/upload" className="btn-primary">Upload new report</Link>
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      {loading && !data ? (
        <Spinner label="Loading reports" />
      ) : data && data.length === 0 ? (
        <div className="panel p-8">
          <p className="font-semibold">No reports yet</p>
          <p className="mt-1 text-ink-soft">Upload a PDF, PNG or JPEG of a blood or lab report to get started.</p>
        </div>
      ) : (
        <div className="panel overflow-x-auto">
          <table className="w-full min-w-[40rem] text-left text-[15px]">
            <thead className="border-b border-line text-sm text-ink-soft">
              <tr>
                <th className="px-4 py-3 font-semibold">Report</th>
                <th className="px-4 py-3 font-semibold">Uploaded</th>
                <th className="px-4 py-3 font-semibold">Report date</th>
                <th className="px-4 py-3 font-semibold">Status</th>
                <th className="px-4 py-3 text-right font-semibold">Values</th>
                <th className="px-4 py-3 font-semibold">Assessment</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {data?.map((r) => (
                <tr key={r.id} className="hover:bg-paper">
                  <td className="px-4 py-3">
                    <Link href={`/reports/${r.id}`} className="font-semibold text-action underline-offset-2 hover:underline">
                      {r.original_filename}
                    </Link>
                  </td>
                  <td className="px-4 py-3">{formatDate(r.uploaded_at)}</td>
                  <td className="px-4 py-3">{formatDate(r.report_date ?? r.specimen_date)}</td>
                  <td className="px-4 py-3">
                    <span className="inline-flex items-center gap-2">
                      <span aria-hidden className={`h-2 w-2 rounded-full ${STATUS_DOT[r.status]}`} />
                      {REPORT_STATUS[r.status]}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-right">{r.status === "verified" ? r.measurement_count : "—"}</td>
                  <td className="px-4 py-3">
                    {r.latest_prediction_id ? (
                      <Link href={`/predictions/${r.latest_prediction_id}`} className="text-action underline-offset-2 hover:underline">
                        View{r.prediction_count > 1 ? ` (${r.prediction_count})` : ""}
                      </Link>
                    ) : (
                      <span className="text-ink-soft">None</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
