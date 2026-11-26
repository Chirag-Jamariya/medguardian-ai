import pandas as pd

# ---------- PATIENTS ----------
patients = pd.read_csv("data/raw/synthea/patients.csv")
patients = patients[["Id", "BIRTHDATE", "GENDER"]].copy()
patients = patients.rename(columns={"Id": "patient_id"})
patients["age"] = 2026 - pd.to_datetime(patients["BIRTHDATE"]).dt.year

# ---------- OBSERVATIONS (labs) ----------
obs = pd.read_csv("data/raw/synthea/observations.csv")

pattern = r"\b(glomerular filtration rate|creatinine|alanine aminotransferase|aspartate aminotransferase|egfr)\b"
mask = obs["DESCRIPTION"].str.lower().str.contains(pattern, na=False, regex=True)
obs_filtered = obs[mask].copy()

print("="*60)
print("Matched lab names found in your data:")
print(obs_filtered["DESCRIPTION"].unique())
print("="*60)

obs_filtered["DATE"] = pd.to_datetime(obs_filtered["DATE"])
obs_filtered = obs_filtered.sort_values("DATE")
obs_filtered["VALUE"] = pd.to_numeric(obs_filtered["VALUE"], errors="coerce")

obs_wide = obs_filtered.pivot_table(
    index="PATIENT", columns="DESCRIPTION", values="VALUE", aggfunc="last"
).reset_index()

# ---------- CONDITIONS ----------
conditions = pd.read_csv("data/raw/synthea/conditions.csv")

cond_pattern = r"\b(kidney|diabetes|hypertension|renal)\b"
cond_mask = conditions["DESCRIPTION"].str.lower().str.contains(cond_pattern, na=False, regex=True)
cond_filtered = conditions[cond_mask].copy()

print("Matched condition names found in your data:")
print(cond_filtered["DESCRIPTION"].unique())
print("="*60)

cond_wide = pd.crosstab(cond_filtered["PATIENT"], cond_filtered["DESCRIPTION"])
cond_wide = (cond_wide > 0).astype(int).reset_index()

# ---------- ALLERGIES ----------
allergies = pd.read_csv("data/raw/synthea/allergies.csv")
allergy_wide = pd.crosstab(allergies["PATIENT"], allergies["DESCRIPTION"])
allergy_wide = (allergy_wide > 0).astype(int).reset_index()

# ---------- MEDICATIONS ----------
meds = pd.read_csv("data/raw/synthea/medications.csv")
meds = meds[["PATIENT", "DESCRIPTION", "START", "STOP"]].copy()
meds.to_parquet("data/interim/medications_clean.parquet")

# ---------- MERGE EVERYTHING ----------
patients_final = patients.merge(obs_wide, left_on="patient_id", right_on="PATIENT", how="left")
patients_final = patients_final.drop(columns=["PATIENT"], errors="ignore")

patients_final = patients_final.merge(cond_wide, left_on="patient_id", right_on="PATIENT", how="left")
patients_final = patients_final.drop(columns=["PATIENT"], errors="ignore")

patients_final = patients_final.merge(allergy_wide, left_on="patient_id", right_on="PATIENT", how="left")
patients_final = patients_final.drop(columns=["PATIENT"], errors="ignore")

lab_cols = [c for c in obs_wide.columns if c != "PATIENT"]
for col in lab_cols:
    patients_final[f"{col}_missing"] = patients_final[col].isnull().astype(int)
    patients_final[col] = patients_final[col].fillna(patients_final[col].median())

patients_final = patients_final.fillna(0)
patients_final.columns = patients_final.columns.astype(str)

patients_final.to_parquet("data/interim/patients_clean.parquet")
print("Saved patients_clean.parquet — shape:", patients_final.shape)
print("Final columns:", patients_final.columns.tolist())