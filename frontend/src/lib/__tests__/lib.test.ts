import { describe, expect, it } from "vitest";
import { errorMessage } from "../api";
import { dose, percent } from "../format";
import { labSource, medSource } from "../provenance";
import { checklistBody, checklistComplete, checklistFrom } from "../../components/condition-checklist";

describe("condition checklist", () => {
  const conditions = [
    { key: "ckd_stage_3", label: "CKD 3", present: false, sources: [] },
    { key: "type_2_diabetes", label: "T2DM", present: true, sources: ["manual"] },
  ];
  const allergies = [{ key: "latex", label: "Latex", present: false, sources: [] }];

  it("pre-ticks recorded items plus those printed on the report", () => {
    const v = checklistFrom(conditions, allergies, ["ckd_stage_3", "not_a_model_item"]);
    expect([...v.conditions].sort()).toEqual(["ckd_stage_3", "type_2_diabetes"]);
    expect(v.allergies.size).toBe(0);
  });
  it("never treats an empty checklist as confirmed unless none-apply is stated", () => {
    const empty = { conditions: new Set<string>(), allergies: new Set<string>(), noneApply: false };
    expect(checklistComplete(empty)).toBe(false);
    expect(checklistComplete({ ...empty, noneApply: true })).toBe(true);
    expect(checklistBody({ ...empty, noneApply: true })).toEqual({ conditions: [], allergies: [], none_apply: true });
  });
});

describe("errorMessage", () => {
  it("reads FastAPI string, validation and structured errors", () => {
    expect(errorMessage("Not signed in")).toBe("Not signed in");
    expect(errorMessage([{ loc: ["body", "email"], msg: "value is not a valid email address" }])).toBe(
      "email: value is not a valid email address",
    );
    expect(errorMessage({ message: "Please fix the highlighted items", errors: [] })).toBe("Please fix the highlighted items");
    expect(errorMessage(null, "fallback")).toBe("fallback");
  });
});

describe("provenance", () => {
  const original = { test_name: "ALT", value: "31", unit: "U/L", reference_range: null };
  it("keeps untouched extracted values as extracted", () => {
    expect(labSource({ test_name: "ALT", value: "31", unit: "U/L", reference_range: "" }, original)).toBe("extracted");
  });
  it("marks any edit as corrected and new rows as manual", () => {
    expect(labSource({ test_name: "ALT", value: "33", unit: "U/L", reference_range: "" }, original)).toBe("corrected");
    expect(labSource({ test_name: "ALT", value: "31", unit: "U/L", reference_range: "" }, null)).toBe("manual");
  });
  it("compares medication doses numerically and flags existing entries", () => {
    const med = { name: "Warfarin", dose_amount: 5, dose_unit: "mg", frequency: null };
    const row = { name: "Warfarin", dose_amount: "5", dose_unit: "mg", frequency: "", existing_medication_id: null };
    expect(medSource(row, med)).toBe("extracted");
    expect(medSource({ ...row, dose_amount: "2.5" }, med)).toBe("corrected");
    expect(medSource({ ...row, existing_medication_id: "id" }, med)).toBe("existing");
    expect(medSource(row, null)).toBe("manual");
  });
});

describe("format", () => {
  it("formats probabilities and doses without inventing values", () => {
    expect(percent(0.6098)).toBe("61.0%");
    expect(percent(null)).toBe("—");
    expect(dose({ dose_amount: 400, dose_unit: "mg", frequency: "as needed" })).toBe("400 mg, as needed");
    expect(dose({})).toBe("Dose not recorded");
  });
});
