from pathlib import Path
import pandas as pd
import numpy as np

# 1. Load dataset
df = pd.read_csv("landescape/Global_Landslide_Catalog_Export_rows.csv")
print("Initial shape:", df.shape)

# 2. Remove duplicate event_ids and drop rows missing core fields
df = df.drop_duplicates(subset=["event_id"]).copy()
df = df.dropna(subset=["event_date", "latitude", "longitude", "landslide_size"]).copy()

# 3. Parse event_date & sort chronologically
df["event_date"] = pd.to_datetime(df["event_date"], errors="coerce")
df = df.dropna(subset=["event_date"]).copy()
df = df.sort_values("event_date").reset_index(drop=True)

# 4. Extract temporal & cyclical features
df["year"] = df["event_date"].dt.year
df["month"] = df["event_date"].dt.month
df["day"] = df["event_date"].dt.day
df["day_of_year"] = df["event_date"].dt.dayofyear
df["sin_month"] = np.sin(2 * np.pi * df["month"] / 12.0)
df["cos_month"] = np.cos(2 * np.pi * df["month"] / 12.0)
df["sin_doy"] = np.sin(2 * np.pi * df["day_of_year"] / 365.25)
df["cos_doy"] = np.cos(2 * np.pi * df["day_of_year"] / 365.25)

# 3D unit-sphere spatial features
lat_rad = np.radians(df["latitude"])
lon_rad = np.radians(df["longitude"])
df["geo_x"] = np.cos(lat_rad) * np.cos(lon_rad)
df["geo_y"] = np.cos(lat_rad) * np.sin(lon_rad)
df["geo_z"] = np.sin(lat_rad)
df["abs_lat"] = df["latitude"].abs()

# 5. Clean categorical & numeric predictors (avoiding post-event impact & text/ID leakage)
cat_cols = ["landslide_category", "landslide_trigger", "landslide_setting", "location_accuracy", "country_name"]
ohe_cols = []
for c in cat_cols:
    if c in df.columns:
        raw_s = df[c].fillna("Unknown").astype(str).str.strip()
        # Group rare categories (< 50 occurrences) into 'Other' for cleaner encoding
        freq = raw_s.value_counts()
        rare = freq[freq < 50].index
        grouped_s = raw_s.replace(rare, "Other")
        df[f"{c}_freq"] = grouped_s.map(grouped_s.value_counts(normalize=True)).astype(float)
        if c != "country_name":
            dummies = pd.get_dummies(grouped_s, prefix=f"ohe_{c}", dtype=int)
            df = pd.concat([df, dummies], axis=1)
            ohe_cols.extend(dummies.columns.tolist())
        df[c] = grouped_s.astype("category").cat.codes

num_cols = ["admin_division_population", "gazeteer_distance"]
for c in num_cols:
    if c in df.columns:
        df[c] = pd.to_numeric(df[c], errors="coerce")
        df[c] = df[c].fillna(df[c].median())

# Log-transform skewed distance/population if present
if "gazeteer_distance" in df.columns:
    df["log_gazeteer_distance"] = np.log1p(df["gazeteer_distance"].clip(lower=0))
if "admin_division_population" in df.columns:
    df["log_admin_pop"] = np.log1p(df["admin_division_population"].clip(lower=0))
    df["pop_is_zero"] = (df["admin_division_population"] <= 0).astype(int)

# 6. Create Classification & Regression targets
# Classification: map landslide_size into clean classes (e.g., small vs medium vs large/other)
size_clean = df["landslide_size"].astype(str).str.lower().str.strip()
size_map = {
    "small": 0,
    "medium": 1,
    "large": 2,
    "very_large": 2,
    "very large": 2,
}
df["target_class_size"] = size_clean.map(size_map)
# If any unexpected size label exists, map cleanly to 3 or drop unmapped
df = df.dropna(subset=["target_class_size"]).copy()
df["target_class_size"] = df["target_class_size"].astype(int)

# Regression: use log_gazeteer_distance (continuous physical distance metric without leakage)
df["target_reg_log_dist"] = df["log_gazeteer_distance"]

# 7. Select clean features + targets (dropping gazeteer_distance leakage/ID/text/raw columns)
feature_cols = [
    "latitude", "longitude", "geo_x", "geo_y", "geo_z", "abs_lat",
    "year", "month", "day", "day_of_year",
    "sin_month", "cos_month", "sin_doy", "cos_doy",
    "landslide_category", "landslide_trigger", "landslide_setting",
    "location_accuracy", "country_name",
    "landslide_category_freq", "landslide_trigger_freq", "landslide_setting_freq",
    "location_accuracy_freq", "country_name_freq",
    "log_admin_pop", "pop_is_zero"
] + ohe_cols
feature_cols = [c for c in feature_cols if c in df.columns]

final_df = df[feature_cols + ["target_class_size", "target_reg_log_dist"]].copy()

# 8. Save cleaned file
Path("processed_data").mkdir(exist_ok=True)
out_path = Path("processed_data/landslide_clean.csv")
final_df.to_csv(out_path, index=False)

print("Final shape:", final_df.shape)
print("Remaining nulls:", final_df.isnull().sum().sum())
print("Final columns:", final_df.columns.tolist())
print("\nClassification class counts (0=Small, 1=Medium, 2=Large/Very Large):")
print(final_df["target_class_size"].value_counts().sort_index())