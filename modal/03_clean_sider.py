import pandas as pd

sider = pd.read_csv("data/raw/sider/meddra_all_se.tsv", sep="\t", header=None)
sider.columns = ["stitch_flat", "stitch_stereo", "umls_id", "meddra_type", "umls_id_2", "side_effect_name"]

print("Loaded SIDER — shape:", sider.shape)
print(sider.head(5))

sider = sider.drop_duplicates()
sider.to_parquet("data/interim/sider_clean.parquet")
print("Saved sider_clean.parquet — shape:", sider.shape)