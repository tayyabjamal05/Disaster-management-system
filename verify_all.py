from pathlib import Path
import pandas as pd

proc_dir = Path("processed_data")
expected_files = [
    "earthquakes_clean.csv",
    "landslide_clean.csv",
    "heatwave_clean.csv",
    "drought_clean.csv",
    "flood_clean.csv",
]

print("=== PROCESSED DATA VERIFICATION ===\n")
for fname in expected_files:
    fpath = proc_dir / fname
    if not fpath.exists():
        print(f"[MISSING] {fpath}")
        continue

    df = pd.read_csv(fpath)
    nulls = int(df.isnull().sum().sum())
    target_cols = [c for c in df.columns if c.startswith("target_")]
    feature_cols = [c for c in df.columns if not c.startswith("target_")]

    print(f"File: {fname}")
    print(f"  Shape       : {df.shape[0]:,} rows x {df.shape[1]} cols (within 150k cap: {df.shape[0] <= 150_000})")
    print(f"  Total Nulls : {nulls}")
    print(f"  Features ({len(feature_cols)}): {feature_cols}")
    print(f"  Targets  ({len(target_cols)}): {target_cols}")

    for t in target_cols:
        if "class" in t:
            vc = df[t].value_counts().sort_index().to_dict()
            print(f"    {t} counts: {vc}")
        else:
            print(
                f"    {t} stats : min={df[t].min():.4f}, median={df[t].median():.4f}, "
                f"mean={df[t].mean():.4f}, max={df[t].max():.4f}"
            )
    print("-" * 65)

# Also inspect schema of the large flood CSV (122,693 rows)
large_flood = Path("flood/69e8dc49b66b0183fe17322d.csv")
if large_flood.exists():
    print("\n=== INSPECTING flood/69e8dc49b66b0183fe17322d.csv ===")
    for enc in ("utf-8", "utf-8-sig", "cp1252", "latin1"):
        try:
            df_lg = pd.read_csv(large_flood, encoding=enc, low_memory=False)
            print(f"Read with encoding={enc}, shape={df_lg.shape}")
            print("Columns:", df_lg.columns.tolist())
            print(df_lg.head(3))
            break
        except UnicodeDecodeError:
            continue