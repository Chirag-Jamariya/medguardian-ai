import hashlib
import json

import numpy as np
import pandas as pd
import pytest

from app.config import get_settings
from app.ml import contract as c
from app.ml.engine import ARTIFACTS, ModelBundle, PatientFeatures, get_bundle


@pytest.fixture(scope="module")
def bundle() -> ModelBundle:
    return get_bundle()


@pytest.fixture(scope="module")
def x_raw() -> pd.DataFrame:
    return pd.read_parquet(get_settings().resolved_model_path() / "X_train.parquet")


def training_matrix(x_raw: pd.DataFrame) -> pd.DataFrame:
    x = x_raw.copy()
    fa = x["drugA"].value_counts(normalize=True).to_dict()
    fb = x["drugB"].value_counts(normalize=True).to_dict()
    x["drugA_freq"] = x["drugA"].map(fa).fillna(0.0)
    x["drugB_freq"] = x["drugB"].map(fb).fillna(0.0)
    x = x.drop(columns=["patient_id", "drugA", "drugB", "BIRTHDATE"])
    x["GENDER"] = x["GENDER"].astype(str).str.upper().map({"M": 1, "F": 0}).fillna(-1)
    x = x.apply(pd.to_numeric, errors="coerce").fillna(0.0)
    x.columns = [c.clean_column(col) for col in x.columns]
    return x


def patient_from_row(r: pd.Series) -> PatientFeatures:
    return PatientFeatures(
        sex=r.GENDER,
        birth_year=pd.to_datetime(r.BIRTHDATE).year,
        labs={k: None if r[s["raw"] + "_missing"] == 1 else float(r[s["raw"]]) for k, s in c.LAB_FEATURES.items()},
        conditions={k for k, v in c.CONDITION_FEATURES.items() if r[v] == 1},
        allergies={k for k, v in c.ALLERGY_FEATURES.items() if r[v] == 1},
    )


def test_artifacts_load_without_modification() -> None:
    model_dir = get_settings().resolved_model_path()
    before = {n: hashlib.sha256((model_dir / n).read_bytes()).hexdigest() for n in ARTIFACTS}
    ModelBundle(model_dir)
    after = {n: hashlib.sha256((model_dir / n).read_bytes()).hexdigest() for n in ARTIFACTS}
    assert before == after


def test_feature_order_matches_metadata_and_boosters(bundle: ModelBundle) -> None:
    meta = json.loads((bundle.model_dir / "model_metadata.json").read_text())
    assert bundle.features == meta["features"]
    assert len(bundle.features) == 48
    assert list(bundle.calibrated.feature_names_in_) == meta["features"]
    assert bundle.base.get_booster().feature_names == meta["features"]


def test_builder_reproduces_every_training_row(bundle: ModelBundle, x_raw: pd.DataFrame) -> None:
    expected = training_matrix(x_raw)
    assert list(expected.columns) == bundle.features
    for i, r in x_raw.iterrows():
        built = bundle.build_vector(patient_from_row(r), r.drugA, r.drugB)
        assert list(built) == bundle.features
        np.testing.assert_array_equal(np.array(list(built.values())), expected.iloc[i].to_numpy(dtype=float))


def test_predictions_equal_direct_artifact_calls(bundle: ModelBundle, x_raw: pd.DataFrame) -> None:
    expected = training_matrix(x_raw)
    rows = [0, 17, 250, 1999, 3179]
    for i in rows:
        r = x_raw.iloc[i]
        (res,) = bundle.predict_pairs(patient_from_row(r), [(r.drugA, r.drugB)])
        direct_cal = bundle.calibrated.predict_proba(expected.iloc[[i]])[0, 1]
        direct_raw = bundle.base.predict_proba(expected.iloc[[i]])[0, 1]
        assert res.calibrated_probability == pytest.approx(direct_cal, abs=1e-12)
        assert res.raw_probability == pytest.approx(direct_raw, abs=1e-7)
        assert res.risk_score == round(direct_cal * 10, 1)
        assert res.alert == (direct_cal >= bundle.threshold)


def test_shap_explains_the_same_inputs(bundle: ModelBundle, x_raw: pd.DataFrame) -> None:
    r = x_raw.iloc[42]
    (res,) = bundle.predict_pairs(patient_from_row(r), [(r.drugA, r.drugB)])
    frame = pd.DataFrame([res.feature_vector], columns=bundle.features)
    margin = float(bundle.base.predict(frame, output_margin=True)[0])
    assert res.shap["base_value"] + sum(res.shap["values"]) == pytest.approx(margin, abs=1e-4)
    for t in res.shap["top"]:
        assert t["value"] == res.feature_vector[bundle.features.index(t["feature"])]


def test_missing_lab_uses_training_median_and_flag(bundle: ModelBundle) -> None:
    p = PatientFeatures(sex="F", birth_year=1960, labs={k: None for k in c.LAB_FEATURES})
    v = bundle.build_vector(p, "lisinopril", "hydrochlorothiazide")
    for k in c.LAB_FEATURES:
        assert v[c.lab_column(k)] == bundle.lab_medians[k]
        assert v[c.lab_missing_column(k)] == 1.0
    p.labs["egfr_mdrd"] = 38.0
    v = bundle.build_vector(p, "lisinopril", "hydrochlorothiazide")
    assert v[c.lab_column("egfr_mdrd")] == 38.0 and v[c.lab_missing_column("egfr_mdrd")] == 0.0
    assert v["age"] == 2026 - 1960 and v["GENDER"] == 0.0


def test_unknown_inputs_fail_safely(bundle: ModelBundle) -> None:
    p = PatientFeatures(sex="M", birth_year=1950, labs={})
    with pytest.raises(ValueError):
        bundle.predict_pairs(p, [("warfarin sodium", "not-a-real-drug")])
    with pytest.raises(ValueError):
        bundle.build_vector(PatientFeatures(sex="X", birth_year=1950, labs={}), "aspirin", "ibuprofen")


def test_drug_resolution_requires_exact_match(bundle: ModelBundle) -> None:
    assert bundle.resolve_drug("Lisinopril 10 MG Oral Tablet")[0] == "lisinopril"
    resolved, candidates = bundle.resolve_drug("Warfarin 5 mg")
    assert resolved is None and candidates[0] == "warfarin sodium"
    resolved, candidates = bundle.resolve_drug("Paracetamol 500 mg")
    assert resolved is None and "acetaminophen" in candidates


@pytest.mark.parametrize(("score", "tier"), [(0.0, "none"), (1.9, "none"), (2.0, "mild"), (4.0, "moderate"),
                                             (6.9, "moderate"), (7.0, "severe"), (10.0, "severe")])
def test_risk_tiers(score: float, tier: str) -> None:
    assert c.risk_tier(score) == tier


def test_dose_surface_matches_training_script(bundle: ModelBundle) -> None:
    x = bundle.dose_poly.transform(np.array([[5.0, 400.0]]))
    assert bundle.dose_surface(5.0, 400.0) == pytest.approx(float(np.clip(bundle.dose_ridge.predict(x)[0], 0.5, 10)))
