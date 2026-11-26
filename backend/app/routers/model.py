from typing import Any

import numpy as np
from fastapi import APIRouter

from app.config import get_settings
from app.deps import CurrentPatient
from app.ml import contract as c
from app.ml.engine import DOSE_A_RANGE, DOSE_B_RANGE, get_bundle
from app.services.documents import ocr_available

router = APIRouter(prefix="/model", tags=["model"])


@router.get("/info")
def info(_: CurrentPatient) -> dict[str, Any]:
    bundle = get_bundle()
    return {
        **bundle.info(),
        "labs": [{"key": k, **v} for k, v in c.LAB_FEATURES.items()],
        "lab_imputation_medians": bundle.lab_medians,
        "components": {
            "xgboost_classifier": {"available": True},
            "isotonic_calibration": {"available": True, "detail": "CalibratedClassifierCV(method='isotonic', cv=3)"},
            "shap_tree_explainer": {
                "available": True,
                "detail": "Explains the base XGBoost model in log-odds. The displayed probability comes from the "
                          "separately fitted calibrated ensemble, so SHAP shows drivers, not an exact decomposition "
                          "of that probability.",
            },
            "dose_surface": {
                "available": True, "illustrative": True,
                "detail": "Quadratic surface fitted in 06_train_model.py to a hand-specified synthetic formula, not "
                          "to patient or drug data. It is not specific to any drug pair and doses are not model inputs.",
            },
            "what_if_simulator": {"available": True, "detail": "Re-runs the same model on a hypothetical regimen."},
            "knowledge_graph": {"available": False,
                                "detail": "Neo4j CYP450/pathway features are designed but not implemented; the model "
                                          "has no knowledge-graph inputs."},
            "drift_monitoring": {"available": False, "detail": "Designed in the report; not implemented."},
            "continual_learning": {"available": False,
                                   "detail": "Not implemented. The deployed model is never retrained automatically."},
            "ocr": {"available": ocr_available(), "language": get_settings().ocr_lang},
            "gemini_extraction": {"available": bool(get_settings().gemini_api_key),
                                  "model": get_settings().gemini_model},
        },
    }


@router.get("/dose-surface")
def dose_surface(_: CurrentPatient, steps: int = 12) -> dict[str, Any]:
    bundle = get_bundle()
    steps = max(4, min(steps, 30))
    a_vals = np.linspace(*DOSE_A_RANGE, steps)
    b_vals = np.linspace(*DOSE_B_RANGE, steps)
    return {
        "illustrative": True,
        "axis_a": {"label": "Dose A (training grid units)", "values": a_vals.round(2).tolist()},
        "axis_b": {"label": "Dose B (training grid units)", "values": b_vals.round(1).tolist()},
        "severity": [[round(bundle.dose_surface(a, b), 2) for a in a_vals] for b in b_vals],
        "scale": {"min": 0.5, "max": 10.0},
    }
