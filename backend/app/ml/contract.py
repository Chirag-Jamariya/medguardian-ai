import re

import pandas as pd

PREPROCESSING_VERSION = "synthea-contract-v1"

AGE_REFERENCE_YEAR = 2026

GENDER_ENCODING = {"M": 1.0, "F": 0.0}

RISK_TIERS = ((7.0, "severe"), (4.0, "moderate"), (2.0, "mild"))
RISK_TIER_FLOOR = "none"


def clean_column(col: str) -> str:
    return col.replace("[", "_").replace("]", "_").replace("<", "_").replace(">", "_").replace(" ", "_")


def normalize_drug_name(name: object) -> str | None:
    if pd.isna(name):  # type: ignore[call-overload]
        return None
    name = str(name).lower().strip()
    name = re.sub(r"\d+(\.\d+)?\s*(mg|mcg|ml|g|%)", "", name)
    junk_words = ["oral", "tablet", "tablets", "capsule", "capsules", "injection",
                  "solution", "injectable", "suspension", "cream", "patch", "extended release"]
    for word in junk_words:
        name = name.replace(word, "")
    name = re.sub(r"\s+", " ", name).strip()
    return name


def risk_tier(risk_score: float) -> str:
    for cutoff, tier in RISK_TIERS:
        if risk_score >= cutoff:
            return tier
    return RISK_TIER_FLOOR


LAB_FEATURES: dict[str, dict[str, str]] = {
    "alt": {
        "raw": "Alanine aminotransferase [Enzymatic activity/volume] in Serum or Plasma",
        "label": "ALT (alanine aminotransferase), serum/plasma",
        "unit": "U/L",
    },
    "ast": {
        "raw": "Aspartate aminotransferase [Enzymatic activity/volume] in Serum or Plasma",
        "label": "AST (aspartate aminotransferase), serum/plasma",
        "unit": "U/L",
    },
    "creatinine_blood": {
        "raw": "Creatinine [Mass/volume] in Blood",
        "label": "Creatinine, whole blood",
        "unit": "mg/dL",
    },
    "creatinine_serum": {
        "raw": "Creatinine [Mass/volume] in Serum or Plasma",
        "label": "Creatinine, serum/plasma",
        "unit": "mg/dL",
    },
    "egfr_mdrd": {
        "raw": "Glomerular filtration rate [Volume Rate/Area] in Serum or Plasma by Creatinine-based formula (MDRD)/1.73 sq M",
        "label": "eGFR (MDRD formula)",
        "unit": "mL/min/1.73m2",
    },
    "uacr": {
        "raw": "Microalbumin/Creatinine [Mass Ratio] in Urine",
        "label": "Urine microalbumin/creatinine ratio",
        "unit": "mg/g",
    },
}

CONDITION_FEATURES: dict[str, str] = {
    "awaiting_kidney_transplant": "Awaiting transplantation of kidney (situation)",
    "ckd_stage_1": "Chronic kidney disease stage 1 (disorder)",
    "ckd_stage_2": "Chronic kidney disease stage 2 (disorder)",
    "ckd_stage_3": "Chronic kidney disease stage 3 (disorder)",
    "ckd_stage_4": "Chronic kidney disease stage 4 (disorder)",
    "cf_related_diabetes": "Diabetes mellitus due to cystic fibrosis (disorder)",
    "type_2_diabetes": "Diabetes mellitus type 2 (disorder)",
    "diabetic_kidney_disease": "Disorder of kidney due to diabetes mellitus (disorder)",
    "essential_hypertension": "Essential hypertension (disorder)",
    "t2dm_microalbuminuria": "Microalbuminuria due to type 2 diabetes mellitus (disorder)",
    "t2dm_neuropathy": "Neuropathy due to type 2 diabetes mellitus (disorder)",
    "t2dm_nonproliferative_retinopathy": "Nonproliferative diabetic retinopathy due to type II diabetes mellitus",
    "t2dm_proteinuria": "Proteinuria due to type 2 diabetes mellitus (disorder)",
}

ALLERGY_FEATURES: dict[str, str] = {
    "allergic_disposition": "Allergic disposition (finding)",
    "animal_dander": "Animal dander (substance)",
    "aspirin": "Aspirin",
    "bee_venom": "Bee venom (substance)",
    "cows_milk": "Cow's milk (substance)",
    "eggs": "Eggs (edible) (substance)",
    "soy": "Glycine max (substance)",
    "grass_pollen": "Grass pollen (substance)",
    "house_dust_mite": "House dust mite (organism)",
    "latex": "Latex (substance)",
    "lisinopril": "Lisinopril",
    "mold": "Mold (organism)",
    "peanut": "Peanut (substance)",
    "penicillin_v": "Penicillin V",
    "shellfish": "Shellfish (substance)",
    "sulfamethoxazole_trimethoprim": "Sulfamethoxazole / Trimethoprim",
    "tree_nut": "Tree nut (substance)",
    "tree_pollen": "Tree pollen (substance)",
    "wheat": "Wheat (substance)",
}

CONDITION_LABELS: dict[str, str] = {
    "awaiting_kidney_transplant": "Awaiting kidney transplant",
    "ckd_stage_1": "Chronic kidney disease, stage 1",
    "ckd_stage_2": "Chronic kidney disease, stage 2",
    "ckd_stage_3": "Chronic kidney disease, stage 3",
    "ckd_stage_4": "Chronic kidney disease, stage 4",
    "cf_related_diabetes": "Diabetes due to cystic fibrosis",
    "type_2_diabetes": "Type 2 diabetes",
    "diabetic_kidney_disease": "Kidney disease due to diabetes",
    "essential_hypertension": "Essential (primary) hypertension",
    "t2dm_microalbuminuria": "Microalbuminuria due to type 2 diabetes",
    "t2dm_neuropathy": "Neuropathy due to type 2 diabetes",
    "t2dm_nonproliferative_retinopathy": "Non-proliferative diabetic retinopathy (type 2 diabetes)",
    "t2dm_proteinuria": "Proteinuria due to type 2 diabetes",
}

ALLERGY_LABELS: dict[str, str] = {
    "allergic_disposition": "General allergic disposition",
    "animal_dander": "Animal dander",
    "aspirin": "Aspirin (drug allergy)",
    "bee_venom": "Bee venom",
    "cows_milk": "Cow's milk",
    "eggs": "Eggs",
    "soy": "Soy",
    "grass_pollen": "Grass pollen",
    "house_dust_mite": "House dust mite",
    "latex": "Latex",
    "lisinopril": "Lisinopril (drug allergy)",
    "mold": "Mold",
    "peanut": "Peanut",
    "penicillin_v": "Penicillin V (drug allergy)",
    "shellfish": "Shellfish",
    "sulfamethoxazole_trimethoprim": "Sulfamethoxazole/trimethoprim (drug allergy)",
    "tree_nut": "Tree nuts",
    "tree_pollen": "Tree pollen",
    "wheat": "Wheat",
}


def lab_column(key: str) -> str:
    return clean_column(LAB_FEATURES[key]["raw"])


def lab_missing_column(key: str) -> str:
    return clean_column(LAB_FEATURES[key]["raw"] + "_missing")


def condition_column(key: str) -> str:
    return clean_column(CONDITION_FEATURES[key])


def allergy_column(key: str) -> str:
    return clean_column(ALLERGY_FEATURES[key])


def feature_labels() -> dict[str, str]:
    labels = {
        "GENDER": "Sex (male=1, female=0)",
        "age": f"Age (years at {AGE_REFERENCE_YEAR})",
        "drugA_freq": "Drug A identity (training-frequency encoding)",
        "drugB_freq": "Drug B identity (training-frequency encoding)",
    }
    for key, spec in LAB_FEATURES.items():
        labels[lab_column(key)] = f"{spec['label']} ({spec['unit']})"
        labels[lab_missing_column(key)] = f"{spec['label']} not on file"
    for key in CONDITION_FEATURES:
        labels[condition_column(key)] = f"Condition: {CONDITION_LABELS[key]}"
    for key in ALLERGY_FEATURES:
        labels[allergy_column(key)] = f"Allergy: {ALLERGY_LABELS[key]}"
    return labels
