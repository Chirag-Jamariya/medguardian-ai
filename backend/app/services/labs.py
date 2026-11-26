import re
from dataclasses import dataclass

from app.ml.contract import LAB_FEATURES

_ALT = re.compile(r"\b(alt|sgpt|alanine\s+(amino)?transaminase|alanine\s+aminotransferase)\b", re.I)
_AST = re.compile(r"\b(ast|sgot|aspartate\s+(amino)?transaminase|aspartate\s+aminotransferase)\b", re.I)
_EGFR = re.compile(r"\b(e-?gfr|glomerular\s+filtration)\b", re.I)
_UACR = re.compile(r"\b(uacr|acr)\b|(micro)?albumin.*creatinine|albumin\s*/\s*creatinine", re.I)
_CREAT = re.compile(r"\bcreatinine\b", re.I)
_CREAT_EXCLUDE = re.compile(r"clearance|ratio|urine|urinary|albumin|kinase", re.I)
_WHOLE_BLOOD = re.compile(r"\b(whole\s+blood|blood)\b", re.I)
_SERUM = re.compile(r"\b(serum|plasma|s\.)", re.I)
_NON_MDRD = re.compile(r"ckd[- ]?epi|cockcroft|schwartz|cystatin", re.I)

_CONVERSIONS: dict[str, dict[str, float]] = {
    "alt": {"u/l": 1.0, "iu/l": 1.0, "ukat/l": 60.0},
    "ast": {"u/l": 1.0, "iu/l": 1.0, "ukat/l": 60.0},
    "creatinine_blood": {"mg/dl": 1.0, "umol/l": 1 / 88.42, "mmol/l": 1000 / 88.42},
    "creatinine_serum": {"mg/dl": 1.0, "umol/l": 1 / 88.42, "mmol/l": 1000 / 88.42},
    "egfr_mdrd": {"ml/min/1.73m2": 1.0, "ml/min/1.73sqm": 1.0, "ml/min/{1.73_m2}": 1.0},
    "uacr": {"mg/g": 1.0, "ug/mg": 1.0, "mg/gcreat": 1.0, "mg/gcr": 1.0, "mg/mmol": 8.84},
}

_PLAUSIBLE: dict[str, tuple[float, float]] = {
    "alt": (0, 5000),
    "ast": (0, 5000),
    "creatinine_blood": (0.05, 25),
    "creatinine_serum": (0.05, 25),
    "egfr_mdrd": (1, 200),
    "uacr": (0, 10000),
}


def canonical_unit(unit: str | None) -> str:
    if not unit:
        return ""
    u = unit.strip().lower().replace("µ", "u").replace("μ", "u").replace("mcg", "ug").replace("²", "2")
    return re.sub(r"\s+", "", u)


@dataclass
class FeatureSuggestion:
    model_feature: str | None
    note: str | None = None


def suggest_feature(test_name: str, specimen: str | None = None, method: str | None = None) -> FeatureSuggestion:
    text = " ".join(filter(None, [test_name, specimen, method]))
    if _EGFR.search(text):
        if _NON_MDRD.search(text):
            return FeatureSuggestion(
                None, "The model was trained on MDRD eGFR; this report uses a different formula, so it is not mapped."
            )
        if re.search(r"mdrd", text, re.I):
            return FeatureSuggestion("egfr_mdrd")
        return FeatureSuggestion(
            "egfr_mdrd", "The eGFR formula is not stated; the model expects MDRD eGFR. Confirm before using it."
        )
    if _UACR.search(text):
        return FeatureSuggestion("uacr")
    if _ALT.search(text):
        return FeatureSuggestion("alt")
    if _AST.search(text):
        return FeatureSuggestion("ast")
    if _CREAT.search(text) and not _CREAT_EXCLUDE.search(text):
        if _WHOLE_BLOOD.search(text) and not _SERUM.search(text):
            return FeatureSuggestion("creatinine_blood")
        return FeatureSuggestion("creatinine_serum")
    return FeatureSuggestion(None)


@dataclass
class Normalised:
    value_numeric: float | None
    normalized_value: float | None
    normalized_unit: str | None
    conversion_note: str | None
    error: str | None = None
    warning: str | None = None


def parse_numeric(raw: str) -> float | None:
    s = raw.strip().replace(",", "")
    if re.fullmatch(r"[-+]?\d+(\.\d+)?", s):
        return float(s)
    return None


def normalise(model_feature: str | None, raw_value: str, unit: str | None) -> Normalised:
    numeric = parse_numeric(raw_value)
    if model_feature is None:
        return Normalised(numeric, None, None, None)
    if model_feature not in LAB_FEATURES:
        return Normalised(numeric, None, None, None, error=f"Unknown model feature '{model_feature}'")
    target_unit = LAB_FEATURES[model_feature]["unit"]
    if numeric is None:
        return Normalised(
            None, None, None, None,
            error=f"'{raw_value}' is not an exact number (e.g. '<5' or text). Enter the exact value or unmap this test.",
        )
    factor = _CONVERSIONS[model_feature].get(canonical_unit(unit))
    if factor is None:
        return Normalised(
            numeric, None, None, None,
            error=f"Unit '{unit or '(none)'}' cannot be converted to {target_unit}. Correct the unit or unmap this test.",
        )
    value = round(numeric * factor, 4)
    note = None if factor == 1.0 else f"Converted {numeric} {unit} to {value} {target_unit} (x{factor:.6g})"
    lo, hi = _PLAUSIBLE[model_feature]
    warning = None
    if not lo <= value <= hi:
        warning = f"{value} {target_unit} is outside the plausible range {lo}-{hi}; check the value and unit."
    if value < 0:
        return Normalised(numeric, None, None, None, error="Negative laboratory values are not valid.")
    return Normalised(numeric, value, target_unit, note, warning=warning)
