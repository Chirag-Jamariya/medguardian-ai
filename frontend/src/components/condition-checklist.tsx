"use client";

import type { ChecklistItem } from "@/lib/api";

export interface ChecklistValue {
  conditions: Set<string>;
  allergies: Set<string>;
  noneApply: boolean;
}

export function checklistFrom(conditions: ChecklistItem[], allergies: ChecklistItem[], extra: string[] = []): ChecklistValue {
  const c = new Set([...conditions.filter((i) => i.present).map((i) => i.key), ...extra.filter((k) => conditions.some((i) => i.key === k))]);
  const a = new Set([...allergies.filter((i) => i.present).map((i) => i.key), ...extra.filter((k) => allergies.some((i) => i.key === k))]);
  return { conditions: c, allergies: a, noneApply: false };
}

export function checklistComplete(v: ChecklistValue): boolean {
  return v.noneApply || v.conditions.size > 0 || v.allergies.size > 0;
}

export function checklistBody(v: ChecklistValue) {
  return { conditions: [...v.conditions], allergies: [...v.allergies], none_apply: v.noneApply };
}

export function ConditionChecklist({
  conditions,
  allergies,
  value,
  onChange,
  fromReport = new Set(),
}: {
  conditions: ChecklistItem[];
  allergies: ChecklistItem[];
  value: ChecklistValue;
  onChange: (v: ChecklistValue) => void;
  fromReport?: Set<string>;
}) {
  const toggle = (group: "conditions" | "allergies", key: string) => {
    const next = new Set(value[group]);
    if (next.has(key)) next.delete(key);
    else next.add(key);
    onChange({ ...value, [group]: next, noneApply: false });
  };
  const empty = value.conditions.size === 0 && value.allergies.size === 0;

  const group = (title: string, items: ChecklistItem[], name: "conditions" | "allergies") => (
    <fieldset>
      <legend className="font-semibold">{title}</legend>
      <div className="mt-2 grid gap-x-6 gap-y-1.5 sm:grid-cols-2">
        {items.map((i) => (
          <label key={i.key} className="flex items-start gap-2 py-0.5 text-[15px]">
            <input type="checkbox" className="mt-1 h-4 w-4 shrink-0" checked={value[name].has(i.key)} onChange={() => toggle(name, i.key)} />
            <span>
              {i.label}
              {fromReport.has(i.key) && <span className="text-sm text-src-extracted"> (printed on this report)</span>}
              {!fromReport.has(i.key) && i.sources.includes("extracted") && value[name].has(i.key) && (
                <span className="text-sm text-ink-soft"> (from an earlier report)</span>
              )}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );

  return (
    <div className="space-y-5">
      {group("Conditions", conditions, "conditions")}
      {group("Allergies", allergies, "allergies")}
      {empty && (
        <label className="flex items-start gap-2 rounded-md border border-[#b08d00]/50 bg-[#b08d00]/8 px-3 py-2 text-[15px]">
          <input
            type="checkbox"
            className="mt-1 h-4 w-4 shrink-0"
            checked={value.noneApply}
            onChange={(e) => onChange({ ...value, noneApply: e.target.checked })}
          />
          <span>
            <span className="font-semibold">None of these conditions or allergies apply to me.</span>{" "}
            <span className="text-ink-soft">The model will treat every item above as absent, so only tick this if it is true.</span>
          </span>
        </label>
      )}
    </div>
  );
}
