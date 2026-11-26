import pandas as pd
import re
from itertools import combinations

# ---------- LOAD CLEANED DATA ----------
patients = pd.read_parquet("data/interim/patients_clean.parquet")
medications = pd.read_parquet("data/interim/medications_clean.parquet")
twosides = pd.read_parquet("data/interim/twosides_clean.parquet")

print("Patients:", patients.shape)
print("Medications:", medications.shape)
print("Twosides:", twosides.shape)

# ---------- STEP A: NORMALIZE DRUG NAMES ----------
# Synthea names look like "Warfarin 5 MG Oral Tablet" — strip dosage/form info
def normalize_drug_name(name):
    if pd.isna(name):
        return None
    name = str(name).lower().strip()
    # remove dosage numbers + units + form words
    name = re.sub(r"\d+(\.\d+)?\s*(mg|mcg|ml|g|%)", "", name)
    junk_words = ["oral", "tablet", "tablets", "capsule", "capsules", "injection",
                  "solution", "injectable", "suspension", "cream", "patch", "extended release"]
    for word in junk_words:
        name = name.replace(word, "")
    name = re.sub(r"\s+", " ", name).strip()
    return name

medications["drug_norm"] = medications["DESCRIPTION"].apply(normalize_drug_name)

# ---------- STEP B: BUILD PATIENT DRUG-PAIR COMBINATIONS ----------
# For each patient, find drugs they were on, then generate every 2-drug combination
pair_rows = []

for patient_id, group in medications.groupby("PATIENT"):
    drugs = group["drug_norm"].dropna().unique().tolist()
    if len(drugs) < 2:
        continue
    for drugA, drugB in combinations(drugs, 2):
        pair_rows.append({"patient_id": patient_id, "drugA": drugA, "drugB": drugB})

pairs_df = pd.DataFrame(pair_rows)
print("\nGenerated patient-drug-pair combinations:", pairs_df.shape)

# ---------- STEP C: LABEL EACH PAIR USING TWOSIDES ----------
# Build a lookup set of known interacting pairs (order doesn't matter, so store both directions)
twosides_pairs = set(zip(twosides["drug_1_norm"], twosides["drug_2_norm"]))
twosides_pairs |= set(zip(twosides["drug_2_norm"], twosides["drug_1_norm"]))  # both directions

def check_interaction(row):
    return int((row["drugA"], row["drugB"]) in twosides_pairs)

pairs_df["label_interacts"] = pairs_df.apply(check_interaction, axis=1)

print("\nLabel distribution:")
print(pairs_df["label_interacts"].value_counts())

# ---------- STEP D: ATTACH PATIENT FEATURES ----------
final_df = pairs_df.merge(patients, on="patient_id", how="left")

print("\nFinal merged shape:", final_df.shape)
print(final_df.head(5))

# ---------- STEP E: SPLIT INTO X (features) AND y (label) ----------
y = final_df["label_interacts"]
X = final_df.drop(columns=["label_interacts"])

# ---------- SAVE ----------
X.to_parquet("data/processed/X_train.parquet")
y.to_frame("label").to_parquet("data/processed/y_train.parquet")

print("\nSaved X_train.parquet — shape:", X.shape)
print("Saved y_train.parquet — shape:", y.shape)