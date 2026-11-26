import { describe, expect, it } from "vitest";
import type { Contribution, LabUsed } from "../api";
import { explainPair, imputedFeatures } from "../explain";

const c = (feature: string, label: string, value: number, shap: number): Contribution => ({ feature, label, value, shap });

const ITEMS: Contribution[] = [
  c("drugB_freq", "Drug B identity (training-frequency encoding)", 0.035, 2.125),
  c("drugA_freq", "Drug A identity (training-frequency encoding)", 0.044, 1.72),
  c("Creatinine__Mass/volume__in_Blood", "Creatinine, whole blood (mg/dL)", 1.2, 0.191),
  c("Glomerular_filtration_rate__Volume_Rate/Area__in_Serum_or_Plasma_by_Creatinine-based_formula_(MDRD)/1.73_sq_M",
    "eGFR (MDRD formula) (mL/min/1.73m2)", 38, 0.101),
  c("Essential_hypertension_(disorder)", "Condition: Essential (primary) hypertension", 0, -0.077),
  c("Aspartate_aminotransferase__Enzymatic_activity/volume__in_Serum_or_Plasma", "AST (aspartate aminotransferase), serum/plasma (U/L)", 31, -0.061),
  c("GENDER", "Sex (male=1, female=0)", 1, 0.06),
  c("age", "Age (years at 2026)", 68, 0.01),
];

const lab = (feature: string, value: number | null): LabUsed => ({
  feature, label: feature, unit: "", value, imputed_value: value === null ? 1.2 : null, measured_at: null, days_old: null,
  measurement_id: null, report_id: null, source: null,
});
const LABS = [lab("creatinine_blood", null), lab("egfr_mdrd", 38), lab("ast", 31), lab("alt", 35), lab("creatinine_serum", 1.8), lab("uacr", 210)];

describe("explainPair", () => {
  it("writes a plain-language summary without mentioning the model", () => {
    const text = explainPair(ITEMS, LABS, "severe");
    expect(text).toBe(
      "The score is high mainly because of the two medicines themselves. " +
        "Your kidney results (eGFR 38 mL/min/1.73m2), having no whole-blood creatinine result on file and being male " +
        "pushed the risk up a little further. Having no essential (primary) hypertension recorded and your liver results " +
        "(AST 31 U/L) lowered it slightly.",
    );
    expect(text.toLowerCase()).not.toContain("model");
    expect(text).not.toContain("SHAP");
  });

  it("explains low scores by what kept them down", () => {
    const low = [
      c("drugA_freq", "Drug A identity (training-frequency encoding)", 0.01, -1.4),
      c("Glomerular_filtration_rate_x", "eGFR (MDRD formula) (mL/min/1.73m2)", 95, -0.3),
      c("age", "Age (years at 2026)", 36, 0.05),
    ];
    expect(explainPair(low, [], "none")).toBe(
      "The score is low mainly because of the combination of these two medicines and your kidney results (eGFR 95 mL/min/1.73m2). " +
        "Your age (36) pushed it up slightly.",
    );
  });

  it("marks lab values that were not on file", () => {
    expect([...imputedFeatures(ITEMS, LABS)]).toEqual(["Creatinine__Mass/volume__in_Blood"]);
  });
});
