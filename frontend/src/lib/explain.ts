import type { Contribution, LabUsed, Tier } from "./api";

type Organ = "kidney" | "liver";

const LABS: { match: (f: string) => boolean; key: string; name: string; organ: Organ }[] = [
  { match: (f) => f.startsWith("Glomerular"), key: "egfr_mdrd", name: "eGFR", organ: "kidney" },
  { match: (f) => f.startsWith("Creatinine__Mass/volume__in_Blood"), key: "creatinine_blood", name: "whole-blood creatinine", organ: "kidney" },
  { match: (f) => f.startsWith("Creatinine__Mass/volume__in_Serum"), key: "creatinine_serum", name: "serum creatinine", organ: "kidney" },
  { match: (f) => f.startsWith("Microalbumin"), key: "uacr", name: "urine albumin/creatinine ratio", organ: "kidney" },
  { match: (f) => f.startsWith("Alanine"), key: "alt", name: "ALT", organ: "liver" },
  { match: (f) => f.startsWith("Aspartate"), key: "ast", name: "AST", organ: "liver" },
];

const NEGLIGIBLE = 0.02;

function labFor(feature: string) {
  return LABS.find((l) => l.match(feature));
}

export function imputedFeatures(items: Contribution[], labsUsed: LabUsed[]): Set<string> {
  const missing = new Set(labsUsed.filter((l) => l.value === null).map((l) => l.feature));
  return new Set(
    items.filter((c) => !c.feature.endsWith("_missing") && missing.has(labFor(c.feature)?.key ?? "")).map((c) => c.feature),
  );
}

function list(parts: string[]): string {
  if (parts.length <= 1) return parts[0] ?? "";
  return `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`;
}

function cap(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1);
}

function unitOf(c: Contribution): string {
  const m = c.label.match(/\(([^()]*)\)$/);
  return m && m[1] !== "U/L" ? ` ${m[1]}` : m ? " U/L" : "";
}

function describe(items: Contribution[], imputed: Set<string>): string[] {
  const phrases: string[] = [];
  const organs: Record<Organ, string[]> = { kidney: [], liver: [] };
  const drugs = items.filter((c) => c.feature === "drugA_freq" || c.feature === "drugB_freq");
  if (drugs.length === 2) phrases.push("the two medicines themselves");
  else if (drugs.length === 1) phrases.push("the combination of these two medicines");

  for (const c of items) {
    if (c.feature === "drugA_freq" || c.feature === "drugB_freq") continue;
    if (c.feature === "age") {
      phrases.push(`your age (${Math.round(c.value)})`);
    } else if (c.feature === "GENDER") {
      phrases.push(c.value === 1 ? "being male" : "being female");
    } else if (c.feature.endsWith("_missing")) {
      const lab = labFor(c.feature);
      if (lab) phrases.push(c.value === 1 ? `having no ${lab.name} result on file` : `having a recent ${lab.name} result`);
    } else if (c.label.startsWith("Condition: ")) {
      const name = c.label.slice("Condition: ".length).toLowerCase();
      phrases.push(c.value === 1 ? `your ${name}` : `having no ${name} recorded`);
    } else if (c.label.startsWith("Allergy: ")) {
      const name = c.label.slice("Allergy: ".length).replace(/ \(drug allergy\)$/, "").toLowerCase();
      phrases.push(c.value === 1 ? `your ${name} allergy` : `having no ${name} allergy recorded`);
    } else {
      const lab = labFor(c.feature);
      if (!lab) continue;
      if (imputed.has(c.feature)) phrases.push(`having no ${lab.name} result on file`);
      else organs[lab.organ].push(`${lab.name} ${Math.round(c.value * 100) / 100}${unitOf(c)}`);
    }
  }
  if (organs.kidney.length) phrases.splice(drugs.length ? 1 : 0, 0, `your kidney results (${organs.kidney.join(", ")})`);
  if (organs.liver.length) phrases.push(`your liver results (${organs.liver.join(", ")})`);
  return phrases;
}

const SIZE = (total: number) => (total >= 0.5 ? "noticeably" : "slightly");

export function explainPair(items: Contribution[], labsUsed: LabUsed[], tier: Tier): string {
  const imputed = imputedFeatures(items, labsUsed);
  const relevant = items.filter((c) => Math.abs(c.shap) >= NEGLIGIBLE);
  const up = relevant.filter((c) => c.shap > 0);
  const down = relevant.filter((c) => c.shap < 0);
  const sum = (xs: Contribution[]) => xs.reduce((s, c) => s + Math.abs(c.shap), 0);
  const level = { none: "low", mild: "mild", moderate: "moderate", severe: "high" }[tier];
  const sentences: string[] = [];

  if (tier === "none") {
    const lowered = describe(down, imputed);
    sentences.push(lowered.length ? `The score is low mainly because of ${list(lowered.slice(0, 2))}.` : "The score is low: nothing pushed it up much.");
    const rest = lowered.slice(2);
    if (rest.length) sentences.push(`${cap(list(rest))} also kept it down.`);
    const raised = describe(up, imputed);
    if (raised.length) sentences.push(`${cap(list(raised))} pushed it up ${SIZE(sum(up))}.`);
    return sentences.join(" ");
  }

  const ranked = [...up].sort((a, b) => b.shap - a.shap);
  const main = ranked.filter((c) => c.shap >= ranked[0].shap * 0.5 || c.feature.endsWith("_freq"));
  const extra = ranked.filter((c) => !main.includes(c));
  const mainPhrases = describe(main, imputed);
  sentences.push(`The score is ${level} mainly because of ${list(mainPhrases) || "several smaller factors"}.`);
  const extraPhrases = describe(extra, imputed);
  if (extraPhrases.length) sentences.push(`${cap(list(extraPhrases))} pushed the risk up ${SIZE(sum(extra)) === "noticeably" ? "further" : "a little further"}.`);
  const downPhrases = describe(down, imputed);
  if (downPhrases.length) sentences.push(`${cap(list(downPhrases))} lowered it ${SIZE(sum(down))}.`);
  return sentences.join(" ");
}
