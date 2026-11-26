import pandas as pd

# ---------- LOAD ----------
twosides = pd.read_csv("data/raw/twosides/TWOSIDES.csv", low_memory=False)
print("Loaded TWOSIDES — shape:", twosides.shape)

# ---------- FORCE NUMERIC TYPES (fixes mixed-type columns) ----------
numeric_cols = ["A", "B", "C", "D", "PRR", "PRR_error", "mean_reporting_frequency"]
for col in numeric_cols:
    twosides[col] = pd.to_numeric(twosides[col], errors="coerce")

# ---------- STANDARDIZE DRUG NAMES ----------
twosides["drug_1_norm"] = twosides["drug_1_concept_name"].str.lower().str.strip()
twosides["drug_2_norm"] = twosides["drug_2_concept_name"].str.lower().str.strip()

# ---------- DROP DUPLICATES ----------
twosides = twosides.drop_duplicates(
    subset=["drug_1_norm", "drug_2_norm", "condition_concept_name"]
)
print("After dedup — shape:", twosides.shape)

# ---------- DROP ROWS WHERE PRR COULDN'T BE PARSED ----------
twosides = twosides.dropna(subset=["PRR"])
print("After dropping bad PRR rows — shape:", twosides.shape)

# ---------- LABEL: EVERY ROW IS A KNOWN INTERACTION ----------
twosides["interacts"] = 1

# ---------- SEVERITY PROXY FROM PRR ----------
twosides["severity_score"] = pd.cut(
    twosides["PRR"],
    bins=[-float("inf"), 2, 5, 10, float("inf")],
    labels=["mild", "moderate", "high", "severe"]
)

# ---------- KEEP ONLY WHAT WE NEED ----------
twosides_clean = twosides[[
    "drug_1_norm", "drug_2_norm", "condition_concept_name",
    "A", "B", "C", "D", "PRR", "PRR_error", "mean_reporting_frequency",
    "interacts", "severity_score"
]].copy()

# ---------- SAVE ----------
twosides_clean.to_parquet("data/interim/twosides_clean.parquet")
print("Saved twosides_clean.parquet — shape:", twosides_clean.shape)
print(twosides_clean.head(5))