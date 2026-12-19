from pathlib import Path
import numpy as np
import pandas as pd

src_path = Path("dragout/drought_data.csv")
print("Loading:", src_path)

# Chunk-wise load karte hain taake badi CSV bhi aasani se handle ho
chunks = []
for chunk in pd.read_csv(src_path, chunksize=100_000):
    chunk = chunk.dropna(subset=["time", "lat", "lon", "SPEI3"]).copy()
    chunks.append(chunk)

df = pd.concat(chunks, ignore_index=True)
print("Rows with valid time, lat, lon, SPEI3:", len(df))

# Parse date & sort chronologically
df["time"] = pd.to_datetime(df["time"], errors="coerce")
df = df.dropna(subset=["time"]).copy()
df = df.drop_duplicates(subset=["time", "lat", "lon"]).copy()
df = df.sort_values(["time", "lat", "lon"]).reset_index(drop=True)

# Temporal & cyclical features
df["year"] = df["time"].dt.year
df["month"] = df["time"].dt.month
df["day_of_year"] = df["time"].dt.dayofyear
df["sin_month"] = np.sin(2 * np.pi * df["month"] / 12.0)
df["cos_month"] = np.cos(2 * np.pi * df["month"] / 12.0)
df["sin_doy"] = np.sin(2 * np.pi * df["day_of_year"] / 365.25)
df["cos_doy"] = np.cos(2 * np.pi * df["day_of_year"] / 365.25)

# Ensure numeric columns and fill any remaining minor NaNs with column median
num_cols = [
    "lat", "lon", "year", "month", "day_of_year",
    "SPEI1", "SPEI6", "SPEI12", "SPI1", "SPI3", "SPI6", "SPI12", "SPEI3"
]
for col in num_cols:
    if col in df.columns:
        df[col] = pd.to_numeric(df[col], errors="coerce")

# Targets from SPEI3 (4-class severity matching server.py & update_drought_4class.py)
df["target_reg_spei3"] = df["SPEI3"]
df["target_class_drought"] = np.where(
    df["SPEI3"] < -2.0, 3,
    np.where(df["SPEI3"] < -1.5, 2,
    np.where(df["SPEI3"] <= -0.5, 1, 0))
).astype(int)

# Exclude SPEI3 itself to avoid direct target leakage
base_cols = [
    "lat", "lon", "year", "month", "day_of_year",
    "sin_month", "cos_month", "sin_doy", "cos_doy",
    "SPEI1", "SPEI6", "SPEI12", "SPI1", "SPI3", "SPI6", "SPI12"
]
for col in base_cols:
    if col in df.columns:
        df[col] = df[col].fillna(df[col].median())

# Domain-knowledge water-balance & multi-scale trend features (zero SPEI3 leakage)
df["water_bal_1"] = df["SPEI1"] - df["SPI1"]
df["water_bal_6"] = df["SPEI6"] - df["SPI6"]
df["water_bal_12"] = df["SPEI12"] - df["SPI12"]
df["spei_trend_1_6"] = df["SPEI1"] - df["SPEI6"]
df["spi_trend_1_3"] = df["SPI1"] - df["SPI3"]
df["spi_trend_3_6"] = df["SPI3"] - df["SPI6"]
df["spi_mean_1_6"] = 0.5 * (df["SPI1"] + df["SPI6"])
df["spei_mean_1_6"] = 0.5 * (df["SPEI1"] + df["SPEI6"])

feature_cols = base_cols + [
    "water_bal_1", "water_bal_6", "water_bal_12",
    "spei_trend_1_6", "spi_trend_1_3", "spi_trend_3_6",
    "spi_mean_1_6", "spei_mean_1_6"
]
feature_cols = [c for c in feature_cols if c in df.columns]

final_df = df[feature_cols + ["target_class_drought", "target_reg_spei3"]].copy()

# Cap at 150,000 rows (most recent rows if larger)
if len(final_df) > 150_000:
    final_df = final_df.tail(150_000).reset_index(drop=True)

Path("processed_data").mkdir(exist_ok=True)
out_path = Path("processed_data/drought_clean.csv")
final_df.to_csv(out_path, index=False)

print("Final shape:", final_df.shape)
print("Remaining nulls:", final_df.isnull().sum().sum())
print("Class counts (0=Normal/Wet, 1=Moderate Drought, 2=Severe/Extreme Drought):")
print(final_df["target_class_drought"].value_counts().sort_index())