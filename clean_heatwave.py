import hashlib
from pathlib import Path
import numpy as np
import pandas as pd

hw_folder = Path("hatewave")
files = sorted([f for f in hw_folder.iterdir() if f.is_file() and f.suffix.lower() == ".csv"])

seen_hashes = set()
dfs = []

for f in files:
    file_hash = hashlib.sha256(f.read_bytes()).hexdigest()
    if file_hash in seen_hashes:
        print(f"Skipping duplicate file: {f.name}")
        continue
    seen_hashes.add(file_hash)
    temp_df = pd.read_csv(f)
    print(f"Loaded {f.name}: {temp_df.shape}")
    dfs.append(temp_df)

df = pd.concat(dfs, ignore_index=True)
print("Merged initial shape:", df.shape)

# Parse date and sort per station
df["DATE"] = pd.to_datetime(df["DATE"], errors="coerce")
df = df.dropna(subset=["DATE", "TMAX"]).copy()
df = df.drop_duplicates(subset=["STATION", "DATE"]).copy()
df = df.sort_values(["STATION", "DATE"]).reset_index(drop=True)

# Check TMAX scale (GHCN sometimes stores tenths of deg C)
print("TMAX min / median / max before scale check:", df["TMAX"].min(), df["TMAX"].median(), df["TMAX"].max())
if df["TMAX"].median() > 75:
    print("Detected tenths of degrees -> dividing TMAX, TMIN, TAVG by 10.0")
    for col in ["TMAX", "TMIN", "TAVG"]:
        if col in df.columns:
            df[col] = df[col] / 10.0

# Fill missing numeric weather columns
for col in ["TMIN", "TAVG", "PRCP", "ELEVATION", "LATITUDE", "LONGITUDE"]:
    if col in df.columns:
        df[col] = pd.to_numeric(df[col], errors="coerce")

df["PRCP"] = df["PRCP"].fillna(0.0)
df["TMIN"] = df.groupby("STATION")["TMIN"].transform(lambda s: s.ffill().bfill())
df["TMIN"] = df["TMIN"].fillna(df["TMIN"].median())

# Past-only lag & rolling features per station (no target leakage)
g = df.groupby("STATION")
df["tmax_lag1"] = g["TMAX"].shift(1)
df["tmax_lag2"] = g["TMAX"].shift(2)
df["tmax_diff1"] = df["tmax_lag1"] - df["tmax_lag2"]
df["tmax_roll3_mean"] = g["TMAX"].transform(lambda s: s.shift(1).rolling(3, min_periods=1).mean())
df["tmax_roll7_mean"] = g["TMAX"].transform(lambda s: s.shift(1).rolling(7, min_periods=1).mean())
df["tmax_roll14_mean"] = g["TMAX"].transform(lambda s: s.shift(1).rolling(14, min_periods=1).mean())
df["tmax_roll7_std"] = g["TMAX"].transform(lambda s: s.shift(1).rolling(7, min_periods=1).std()).fillna(0.0)
df["tmax_anom7"] = df["tmax_lag1"] - df["tmax_roll7_mean"]
df["tmin_lag1"] = g["TMIN"].shift(1)
df["temp_range_lag1"] = df["tmax_lag1"] - df["tmin_lag1"]
df["prcp_lag1"] = g["PRCP"].shift(1)
df["prcp_roll7_sum"] = g["PRCP"].transform(lambda s: s.shift(1).rolling(7, min_periods=1).sum())

# Calendar & cyclical features
df["year"] = df["DATE"].dt.year
df["month"] = df["DATE"].dt.month
df["day_of_year"] = df["DATE"].dt.dayofyear
df["sin_doy"] = np.sin(2 * np.pi * df["day_of_year"] / 365.25)
df["cos_doy"] = np.cos(2 * np.pi * df["day_of_year"] / 365.25)
df["sin_month"] = np.sin(2 * np.pi * df["month"] / 12.0)
df["cos_month"] = np.cos(2 * np.pi * df["month"] / 12.0)

# Drop rows where lag1 is NaN (first day of each station)
df = df.dropna(subset=["tmax_lag1", "tmax_lag2", "tmin_lag1", "prcp_lag1"]).copy()

# Targets
df["target_reg_tmax"] = df["TMAX"]
# Heatwave threshold: >= 40°C (or if max < 40, top 15% threshold)
thresh = 40.0 if df["TMAX"].quantile(0.85) >= 38.0 else df["TMAX"].quantile(0.85)
df["target_class_heatwave"] = (df["TMAX"] >= thresh).astype(int)
print(f"Heatwave threshold used: {thresh:.2f}")

# Cap at 150,000 rows if needed
if len(df) > 150_000:
    df = df.tail(150_000).reset_index(drop=True)

feature_cols = [
    "LATITUDE", "LONGITUDE", "ELEVATION",
    "year", "month", "day_of_year",
    "sin_doy", "cos_doy",
    "tmax_lag1", "tmax_lag2",
    "tmax_roll3_mean", "tmax_roll7_mean", "tmax_roll14_mean", "tmax_roll7_std",
    "tmin_lag1", "temp_range_lag1", "prcp_lag1", "prcp_roll7_sum",
]
feature_cols = [c for c in feature_cols if c in df.columns]

final_df = df[feature_cols + ["target_class_heatwave", "target_reg_tmax"]].copy()

Path("processed_data").mkdir(exist_ok=True)
final_df.to_csv("processed_data/heatwave_clean.csv", index=False)

print("Final shape:", final_df.shape)
print("Remaining nulls:", final_df.isnull().sum().sum())
print("Class distribution (0=Normal, 1=Heatwave):")
print(final_df["target_class_heatwave"].value_counts().sort_index())