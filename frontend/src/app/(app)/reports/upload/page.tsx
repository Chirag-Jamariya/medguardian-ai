"use client";

import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { ApiError, type ReportSummary } from "@/lib/api";
import { bytes } from "@/lib/format";
import { Notice } from "@/components/ui";

const MAX = 10 * 1024 * 1024;
const ACCEPT = { "application/pdf": "PDF", "image/png": "PNG", "image/jpeg": "JPEG" } as const;

function csrf(): string {
  return document.cookie.split("; ").find((c) => c.startsWith("mg_csrf="))?.slice(8) ?? "";
}

export default function UploadPage() {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [drag, setDrag] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  function choose(f: File | undefined) {
    setError(null);
    if (!f) return;
    const ext = f.name.toLowerCase().split(".").pop();
    const type = f.type || (ext === "pdf" ? "application/pdf" : ext === "png" ? "image/png" : ext === "jpg" || ext === "jpeg" ? "image/jpeg" : "");
    if (!(type in ACCEPT)) return setError("Choose a PDF, PNG or JPEG file.");
    if (f.size > MAX) return setError(`That file is ${bytes(f.size)}. The limit is 10 MB.`);
    if (f.size === 0) return setError("That file is empty.");
    setFile(f);
  }

  function upload() {
    if (!file) return;
    const body = new FormData();
    body.append("file", file);
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/reports/upload");
    xhr.setRequestHeader("X-CSRF-Token", csrf());
    xhr.upload.onprogress = (e) => e.lengthComputable && setProgress(e.loaded / e.total);
    xhr.onerror = () => {
      setProgress(null);
      setError("The upload did not reach the server. Check your connection and try again.");
    };
    xhr.onload = () => {
      const res = JSON.parse(xhr.responseText || "null");
      if (xhr.status === 202) {
        router.push(`/reports/${(res as ReportSummary).id}`);
        return;
      }
      setProgress(null);
      if (xhr.status === 401) return router.replace("/login?next=/reports/upload");
      const detail = res?.detail;
      setError(new ApiError(xhr.status, detail?.message ?? detail ?? "Upload failed.", detail).message);
    };
    setProgress(0);
    xhr.send(body);
  }

  return (
    <div className="max-w-2xl space-y-6">
      <div>
        <h1 className="page-title">Upload a report</h1>
        <p className="mt-1 text-ink-soft">
          We read the values from your report, then show you everything we found so you can check and correct it.
          Nothing is used for an assessment until you confirm it.
        </p>
      </div>

      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          choose(e.dataTransfer.files[0]);
        }}
        className={`rounded-lg border-2 border-dashed p-10 text-center transition-colors ${
          drag ? "border-action bg-action/5" : "border-line bg-surface"
        }`}
      >
        <p className="font-semibold">Drag a file here</p>
        <p className="mt-1 text-sm text-ink-soft">PDF, PNG or JPEG, up to 10 MB</p>
        <button type="button" className="btn-secondary mt-4" onClick={() => input.current?.click()}>
          Choose a file
        </button>
        <input
          ref={input}
          type="file"
          accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
          className="sr-only"
          aria-label="Report file"
          onChange={(e) => choose(e.target.files?.[0])}
        />
      </div>

      {error && <Notice tone="error">{error}</Notice>}

      {file && (
        <div className="panel flex flex-wrap items-center justify-between gap-4 p-4">
          <div className="min-w-0">
            <p className="truncate font-semibold">{file.name}</p>
            <p className="text-sm text-ink-soft">
              {ACCEPT[file.type as keyof typeof ACCEPT] ?? file.name.split(".").pop()?.toUpperCase()} · {bytes(file.size)}
            </p>
          </div>
          {progress === null ? (
            <button className="btn-primary" onClick={upload}>Upload and read report</button>
          ) : (
            <div className="w-48" role="progressbar" aria-valuenow={Math.round(progress * 100)} aria-valuemin={0} aria-valuemax={100}>
              <div className="h-2 overflow-hidden rounded-full bg-line">
                <div className="h-full bg-action transition-[width]" style={{ width: `${progress * 100}%` }} />
              </div>
              <p className="mt-1 text-sm text-ink-soft">
                {progress < 1 ? `Uploading ${Math.round(progress * 100)}%` : "Uploaded, opening…"}
              </p>
            </div>
          )}
        </div>
      )}

      <div className="text-sm text-ink-soft">
        <p className="font-semibold text-ink">What happens to your file</p>
        <ul className="mt-1 list-disc space-y-1 pl-5">
          <li>It is stored privately on the MedGuardian server and only your account can open it.</li>
          <li>Its text is read on the MedGuardian server. Scanned pages and photos are read with local OCR (Tesseract).</li>
          <li>
            Names, phone numbers, emails and ID numbers are removed from the text before it is sent to Google Gemini,
            which picks out the lab values and medicines.
          </li>
          <li>
            For scans and photos, Gemini also gets the page image so it can catch OCR mistakes. Lines the OCR recognises
            as personal details are blacked out first.
          </li>
        </ul>
      </div>
    </div>
  );
}
