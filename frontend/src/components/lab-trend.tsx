"use client";

import { useState } from "react";
import type { Lab } from "@/lib/api";
import { formatDate } from "@/lib/format";

const W = 320;
const H = 110;
const PAD = { l: 36, r: 12, t: 12, b: 22 };

export function LabTrend({ title, unit, points }: { title: string; unit: string; points: Lab[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const data = points
    .filter((p) => p.normalized_value !== null)
    .map((p) => ({ t: new Date(`${p.measured_at}T00:00:00`).getTime(), v: p.normalized_value as number, lab: p }));
  if (data.length === 0) return null;

  const tMin = Math.min(...data.map((d) => d.t));
  const tMax = Math.max(...data.map((d) => d.t));
  const vMin = Math.min(...data.map((d) => d.v));
  const vMax = Math.max(...data.map((d) => d.v));
  const vPad = (vMax - vMin || Math.abs(vMax) || 1) * 0.15;
  const lo = Math.max(0, vMin - vPad);
  const hi = vMax + vPad;
  const x = (t: number) => (tMax === tMin ? (PAD.l + W - PAD.r) / 2 : PAD.l + ((t - tMin) / (tMax - tMin)) * (W - PAD.l - PAD.r));
  const y = (v: number) => PAD.t + (1 - (v - lo) / (hi - lo)) * (H - PAD.t - PAD.b);
  const path = data.map((d, i) => `${i ? "L" : "M"}${x(d.t).toFixed(1)},${y(d.v).toFixed(1)}`).join(" ");
  const active = hover !== null ? data[hover] : data[data.length - 1];

  return (
    <figure className="panel p-4">
      <figcaption className="flex items-baseline justify-between gap-2">
        <span className="font-semibold">{title}</span>
        <span className="text-sm text-ink-soft">
          {active.v} {unit} · {formatDate(active.lab.measured_at)}
        </span>
      </figcaption>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="mt-2 w-full"
        role="img"
        aria-label={`${title}: ${data.map((d) => `${d.v} ${unit} on ${d.lab.measured_at}`).join("; ")}`}
        onMouseLeave={() => setHover(null)}
      >
        {[lo, hi].map((v) => (
          <g key={v}>
            <line x1={PAD.l} x2={W - PAD.r} y1={y(v)} y2={y(v)} stroke="var(--line)" strokeWidth={1} />
            <text x={PAD.l - 6} y={y(v) + 4} textAnchor="end" fontSize={10} fill="var(--ink-soft)">
              {Math.round(v * 10) / 10}
            </text>
          </g>
        ))}
        <path d={path} fill="none" stroke="var(--action)" strokeWidth={2} strokeLinejoin="round" />
        {hover !== null && (
          <line x1={x(active.t)} x2={x(active.t)} y1={PAD.t} y2={H - PAD.b} stroke="var(--ink-soft)" strokeDasharray="3 3" />
        )}
        {data.map((d, i) => (
          <g key={d.lab.id} onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)} tabIndex={0}>
            <circle cx={x(d.t)} cy={y(d.v)} r={14} fill="transparent" />
            <circle cx={x(d.t)} cy={y(d.v)} r={4} fill="var(--action)" stroke="var(--surface)" strokeWidth={2} />
          </g>
        ))}
        <text x={PAD.l} y={H - 6} fontSize={10} fill="var(--ink-soft)">
          {formatDate(data[0].lab.measured_at)}
        </text>
        {data.length > 1 && (
          <text x={W - PAD.r} y={H - 6} fontSize={10} textAnchor="end" fill="var(--ink-soft)">
            {formatDate(data[data.length - 1].lab.measured_at)}
          </text>
        )}
      </svg>
    </figure>
  );
}
