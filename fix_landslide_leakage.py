from pathlib import Path
import pandas as pd

path = Path("processed_data/landslide_clean.csv")
df = pd.read_csv(path)

print("Original shape:", df.shape)
print("Columns:", df.columns.tolist())

target_reg = "target_reg_log_dist"
if target_reg in df.columns:
    num_df = df.select_dtypes(include="number")
    corrs = num_df.corr()[target_reg].sort_values(ascending=False)
    print("\nCorrelation with target_reg_log_dist:")
    print(corrs)

# Drop direct distance feature(s) that cause target leakage / trivial inversion
leaky_cols = [
    c for c in df.columns
    if c != target_reg and ("dist" in c.lower() or "gazeteer" in c.lower())
]
print("\nDropping leaky columns:", leaky_cols)

df_clean = df.drop(columns=leaky_cols).copy()
df_clean = df_clean.dropna().reset_index(drop=True)

df_clean.to_csv(path, index=False)
print("\nUpdated landslide_clean.csv shape:", df_clean.shape)
print("Remaining nulls:", int(df_clean.isnull().sum().sum()))
print("Remaining columns:", df_clean.columns.tolist())