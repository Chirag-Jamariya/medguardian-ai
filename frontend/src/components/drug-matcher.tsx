"use client";

import { useEffect, useId, useState } from "react";
import { api } from "@/lib/api";

export function DrugMatcher({
  value,
  candidates,
  onChange,
  label = "Match in model's drug list",
}: {
  value: string | null;
  candidates: string[];
  onChange: (key: string | null) => void;
  label?: string;
}) {
  const id = useId();
  const [searching, setSearching] = useState(false);
  const [q, setQ] = useState("");
  const [results, setResults] = useState<string[]>([]);

  useEffect(() => {
    if (!searching) return;
    const t = setTimeout(() => {
      api<string[]>(`/medications/vocabulary?q=${encodeURIComponent(q)}`).then(setResults).catch(() => setResults([]));
    }, 200);
    return () => clearTimeout(t);
  }, [q, searching]);

  const options = Array.from(new Set([...(value ? [value] : []), ...candidates]));
  return (
    <div>
      <label htmlFor={id} className="mb-1 block text-xs font-semibold text-ink-soft">{label}</label>
      {!searching ? (
        <div className="flex gap-2">
          <select
            id={id}
            className={`field py-1.5 text-sm ${value ? "" : "border-[#b08d00]"}`}
            value={value ?? ""}
            onChange={(e) => onChange(e.target.value || null)}
          >
            <option value="">{options.length ? "Choose a match…" : "No match found"}</option>
            {options.map((o) => (
              <option key={o} value={o}>{o}</option>
            ))}
          </select>
          <button type="button" className="btn-quiet shrink-0 text-sm" onClick={() => setSearching(true)}>Search</button>
        </div>
      ) : (
        <div className="space-y-1">
          <div className="flex gap-2">
            <input
              id={id}
              autoFocus
              className="field py-1.5 text-sm"
              placeholder="Type part of a drug name"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
            <button type="button" className="btn-quiet shrink-0 text-sm" onClick={() => setSearching(false)}>Cancel</button>
          </div>
          <ul className="max-h-40 overflow-auto rounded-md border border-line bg-surface text-sm">
            {results.map((r) => (
              <li key={r}>
                <button
                  type="button"
                  className="block w-full px-3 py-1.5 text-left hover:bg-paper"
                  onClick={() => {
                    onChange(r);
                    setSearching(false);
                  }}
                >
                  {r}
                </button>
              </li>
            ))}
            {results.length === 0 && <li className="px-3 py-1.5 text-ink-soft">No drugs in the model&apos;s list match.</li>}
          </ul>
        </div>
      )}
    </div>
  );
}
