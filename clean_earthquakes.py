from pathlib import Path
import pandas as pd
import numpy as np

# 1. Load dataset
df = pd.read_csv("earthquakes/Earth.csv")
print("Initial shape:", df.shape)
print("Event types:\n", df["type"].value_counts(), "\n")

# 2. Keep only actual earthquakes & remove duplicate IDs
df = df[df["type"] == "earthquake"].copy()
df = df.drop_duplicates(subset=["id"]).copy()

# 3. Parse time & sort chronologically (important for time-based train/test split)
df["time"] = pd.to_datetime(df["time"], utc=True)
df = df.sort_values("time").reset_index(drop=True)

# 4. Extract temporal & cyclical features
df["year"] = df["time"].dt.year
df["month"] = df["time"].dt.month
df["day"] = df["time"].dt.day
df["hour"] = df["time"].dt.hour
df["day_of_year"] = df["time"].dt.dayofyear

df["sin_hour"] = np.sin(2 * np.pi * df["hour"] / 24.0)
df["cos_hour"] = np.cos(2 * np.pi * df["hour"] / 24.0)
df["sin_doy"] = np.sin(2 * np.pi * df["day_of_year"] / 365.25)
df["cos_doy"] = np.cos(2 * np.pi * df["day_of_year"] / 365.25)

# 3D unit-sphere spatial features + seismic geometry interactions
lat_rad = np.radians(df["latitude"])
lon_rad = np.radians(df["longitude"])
df["geo_x"] = np.cos(lat_rad) * np.cos(lon_rad)
df["geo_y"] = np.cos(lat_rad) * np.sin(lon_rad)
df["geo_z"] = np.sin(lat_rad)

# 5. Drop leakage columns, IDs, text metadata & >50% missing columns
drop_cols = [
    "id", "updated", "place", "type", "status", "net",
    "locationSource", "magSource", "magType",
    "magError", "magNst", "dmin", "horizontalError"
]
df = df.drop(columns=[c for c in drop_cols if c in df.columns])

# 6. Impute remaining numeric missing values with median
for col in ["nst", "gap", "depthError", "rms"]:
    if col in df.columns:
        df[col] = pd.to_numeric(df[col], errors="coerce")
        df[col] = df[col].fillna(df[col].median())

df["log_depth"] = np.log1p(df["depth"].clip(lower=0))
df["log_nst"] = np.log1p(df["nst"].clip(lower=0))
df["nst_gap_ratio"] = df["nst"] / (df["gap"] + 1.0)

# 7. Create Regression & Classification targets
df["target_reg_mag"] = df["mag"]
df["target_class_severity"] = pd.cut(
    df["mag"],
    bins=[-np.inf, 4.5, 5.5, np.inf],
    labels=[0, 1, 2],
    right=False
).astype(int)

# Drop raw 'mag' and 'time' so only clean features + targets remain
df = df.drop(columns=["mag", "time"])

# 8. Save cleaned file
Path("processed_data").mkdir(exist_ok=True)
out_path = Path("processed_data/earthquakes_clean.csv")
df.to_csv(out_path, index=False)

print("Final shape:", df.shape)
print("Remaining nulls:", df.isnull().sum().sum())
print("Final columns:", df.columns.tolist())
print("\nClassification class counts (0=Light <4.5, 1=Moderate 4.5-5.5, 2=Strong >=5.5):")
print(df["target_class_severity"].value_counts().sort_index())