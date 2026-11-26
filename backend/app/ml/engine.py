import difflib
import hashlib
import json
import re
import warnings
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import xgboost as xgb

from app.config import get_settings
from app.ml import contract as c

ARTIFACTS = (
    "model_metadata.json",
    "calibrated_classifier.joblib",
    "xgb_model.json",
    "shap_explainer.joblib",
    "dose_surface.joblib",
    "X_train.parquet",
)

DOSE_A_RANGE = (1.0, 10.0)
DOSE_B_RANGE = (100.0, 1000.0)


DRUG_NAME_ALIASES = {
    "paracetamol": "acetaminophen",
    "salbutamol": "albuterol",
    "frusemide": "furosemide",
    "glyceryl trinitrate": "nitroglycerin",
    "adrenaline": "epinephrine",
    "noradrenaline": "norepinephrine",
    "pethidine": "meperidine",
    "co-trimoxazole": "sulfamethoxazole / trimethoprim",
}


class ModelUnavailable(RuntimeError):
    pass


@dataclass
class PatientFeatures:
    sex: str
    birth_year: int
    labs: dict[str, float | None]
    conditions: set[str] = field(default_factory=set)
    allergies: set[str] = field(default_factory=set)


@dataclass
class PairResult:
    drug_a: str
    drug_b: str
    raw_probability: float
    calibrated_probability: float
    risk_score: float
    risk_tier: str
    alert: bool
    feature_vector: list[float]
    shap: dict[str, Any]


class ModelBundle:
    def __init__(self, model_dir: Path):
        missing = [name for name in ARTIFACTS if not (model_dir / name).is_file()]
        if missing:
            raise ModelUnavailable(f"Missing model artifacts in {model_dir}: {', '.join(missing)}")
        self.model_dir = model_dir
        self.meta = json.loads((model_dir / "model_metadata.json").read_text())
        self.features: list[str] = list(self.meta["features"])
        self.threshold = float(self.meta["optimal_threshold"])

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.calibrated = joblib.load(model_dir / "calibrated_classifier.joblib")
            self.explainer = joblib.load(model_dir / "shap_explainer.joblib")
            self.dose_poly, self.dose_ridge = joblib.load(model_dir / "dose_surface.joblib")
        self.base = xgb.XGBClassifier()
        self.base.load_model(model_dir / "xgb_model.json")

        self._check_feature_contract()
        self._derive_preprocessing(pd.read_parquet(model_dir / "X_train.parquet"))
        self.version = self._fingerprint()


    def _check_feature_contract(self) -> None:
        expected = (
            ["GENDER", "age"]
            + [c.lab_column(k) for k in c.LAB_FEATURES]
            + [c.condition_column(k) for k in c.CONDITION_FEATURES]
            + [c.allergy_column(k) for k in c.ALLERGY_FEATURES]
            + [c.lab_missing_column(k) for k in c.LAB_FEATURES]
            + ["drugA_freq", "drugB_freq"]
        )
        if expected != self.features:
            raise ModelUnavailable("model_metadata.json features do not match the transcribed input contract")
        if list(self.calibrated.feature_names_in_) != self.features:
            raise ModelUnavailable("Calibrated classifier feature order differs from model_metadata.json")
        if list(self.base.get_booster().feature_names or []) != self.features:
            raise ModelUnavailable("xgb_model.json feature order differs from model_metadata.json")

    def _derive_preprocessing(self, x_raw: pd.DataFrame) -> None:
        self.freq_a: dict[str, float] = x_raw["drugA"].value_counts(normalize=True).to_dict()
        self.freq_b: dict[str, float] = x_raw["drugB"].value_counts(normalize=True).to_dict()
        self.vocabulary: list[str] = sorted(set(x_raw["drugA"]) | set(x_raw["drugB"]))

        self.lab_medians: dict[str, float] = {}
        for key, spec in c.LAB_FEATURES.items():
            imputed = x_raw.loc[x_raw[spec["raw"] + "_missing"] == 1, spec["raw"]].unique()
            if len(imputed) != 1:
                raise ModelUnavailable(f"Cannot recover a unique imputation median for {key}")
            self.lab_medians[key] = float(imputed[0])

        self._vocab_tokens = {k: set(re.findall(r"[a-z][a-z0-9-]+", k)) for k in self.vocabulary}

    def _fingerprint(self) -> str:
        h = hashlib.sha256()
        for name in ARTIFACTS:
            h.update(name.encode())
            h.update(hashlib.sha256((self.model_dir / name).read_bytes()).digest())
        return f"xgb-isotonic-{h.hexdigest()[:12]}"


    def resolve_drug(self, name: str) -> tuple[str | None, list[str]]:
        norm = c.normalize_drug_name(name) or ""
        if norm in self.freq_a or norm in self.freq_b:
            return norm, [norm]
        for alias, us_name in DRUG_NAME_ALIASES.items():
            norm = re.sub(rf"\b{alias}\b", us_name, norm)
        stop = {"hr", "day", "pack", "actuat", "ml", "unt", "mg", "tab", "tabs", "cap", "caps", "once", "daily"}
        tokens = {t for t in re.findall(r"[a-z][a-z0-9-]+", norm) if t not in stop and len(t) >= 3}
        scored = []
        if tokens:
            for key, ktoks in self._vocab_tokens.items():
                hits = len(tokens & ktoks)
                if hits:
                    scored.append((-hits / len(tokens), len(ktoks), key))
        candidates = [k for *_, k in sorted(scored)]
        if not candidates:
            candidates = difflib.get_close_matches(norm, self.vocabulary, n=5, cutoff=0.6)
        return None, candidates[:8]

    def is_known_drug(self, key: str) -> bool:
        return key in self.freq_a or key in self.freq_b


    def build_vector(self, p: PatientFeatures, drug_a: str, drug_b: str) -> dict[str, float]:
        if p.sex not in c.GENDER_ENCODING:
            raise ValueError("sex must be 'M' or 'F'")
        row: dict[str, float] = {
            "GENDER": c.GENDER_ENCODING[p.sex],
            "age": float(c.AGE_REFERENCE_YEAR - p.birth_year),
        }
        for key in c.LAB_FEATURES:
            value = p.labs.get(key)
            row[c.lab_column(key)] = self.lab_medians[key] if value is None else float(value)
            row[c.lab_missing_column(key)] = 1.0 if value is None else 0.0
        for key in c.CONDITION_FEATURES:
            row[c.condition_column(key)] = 1.0 if key in p.conditions else 0.0
        for key in c.ALLERGY_FEATURES:
            row[c.allergy_column(key)] = 1.0 if key in p.allergies else 0.0
        row["drugA_freq"] = float(self.freq_a.get(drug_a, 0.0))
        row["drugB_freq"] = float(self.freq_b.get(drug_b, 0.0))
        return {f: row[f] for f in self.features}


    def predict_pairs(self, p: PatientFeatures, pairs: list[tuple[str, str]], top_k: int = 8) -> list[PairResult]:
        if not pairs:
            return []
        for a, b in pairs:
            if not (self.is_known_drug(a) and self.is_known_drug(b)):
                raise ValueError("Every drug must be resolved to the model vocabulary before scoring")
        frame = pd.DataFrame([self.build_vector(p, a, b) for a, b in pairs], columns=self.features)
        calibrated = self.calibrated.predict_proba(frame)[:, 1]
        raw = self.base.predict_proba(frame)[:, 1]
        shap_values = np.asarray(self.explainer.shap_values(frame))
        base_value = float(np.ravel(self.explainer.expected_value)[0])

        results = []
        for i, (a, b) in enumerate(pairs):
            prob = float(calibrated[i])
            score = round(prob * 10.0, 1)
            order = np.argsort(-np.abs(shap_values[i]), kind="stable")
            contributions = [
                {"feature": self.features[j], "value": float(frame.iat[i, j]), "shap": float(shap_values[i, j])}
                for j in order
            ]
            results.append(
                PairResult(
                    drug_a=a,
                    drug_b=b,
                    raw_probability=float(raw[i]),
                    calibrated_probability=prob,
                    risk_score=score,
                    risk_tier=c.risk_tier(score),
                    alert=prob >= self.threshold,
                    feature_vector=[float(v) for v in frame.iloc[i].tolist()],
                    shap={
                        "space": "log-odds of the base XGBoost model",
                        "base_value": base_value,
                        "values": [float(v) for v in shap_values[i]],
                        "top": [d for d in contributions[:top_k] if d["shap"] != 0.0],
                    },
                )
            )
        return results

    def dose_surface(self, dose_a: float, dose_b: float) -> float:
        x = self.dose_poly.transform(np.array([[dose_a, dose_b]]))
        return float(np.clip(self.dose_ridge.predict(x)[0], 0.5, 10.0))

    def info(self) -> dict[str, Any]:
        return {
            "model_version": self.version,
            "preprocessing_version": c.PREPROCESSING_VERSION,
            "n_features": len(self.features),
            "decision_threshold": self.threshold,
            "test_metrics": self.meta.get("test_metrics", {}),
            "risk_tiers": [{"min_score": cut, "tier": tier} for cut, tier in c.RISK_TIERS]
            + [{"min_score": 0.0, "tier": c.RISK_TIER_FLOOR}],
            "drug_vocabulary_size": len(self.vocabulary),
        }


@lru_cache
def get_bundle() -> ModelBundle:
    return ModelBundle(get_settings().resolved_model_path())
