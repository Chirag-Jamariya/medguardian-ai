import json
import pandas as pd

with open("data/raw/faers/drug-event-0014-of-0036.json") as f:
    data = json.load(f)

rows = []
for r in data["results"]:
    drugs = [d.get("medicinalproduct") for d in r.get("patient", {}).get("drug", [])]
    reactions = [rx.get("reactionmeddrapt") for rx in r.get("patient", {}).get("reaction", [])]
    rows.append({
        "drugs": drugs,
        "reactions": reactions,
        "age": r.get("patient", {}).get("patientonsetage"),
        "sex": r.get("patient", {}).get("patientsex"),
    })

faers_df = pd.DataFrame(rows)
print("Loaded FAERS — shape:", faers_df.shape)
print(faers_df.head(5))

faers_df.to_parquet("data/interim/faers_clean.parquet")
print("Saved faers_clean.parquet — shape:", faers_df.shape)