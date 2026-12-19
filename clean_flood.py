import hashlib
from pathlib import Path
import numpy as np
import pandas as pd


def read_csv_safe(path: Path) -> pd.DataFrame:
    for enc in ("utf-8", "utf-8-sig", "cp1252", "latin1"):
        try:
            return pd.read_csv(path, encoding=enc, low_memory=False)
        except UnicodeDecodeError:
            continue
    return pd.read_csv(path, encoding="utf-8", encoding_errors="replace", low_memory=False)


fl_folder = Path("flood")
files = sorted([f for f in fl_folder.iterdir() if f.is_file() and f.suffix.lower() == ".csv"])

seen_hashes = set()
emdat_parts = []
regional_parts = []

for f in files:
    h = hashlib.sha256(f.read_bytes()).hexdigest()
    if h in seen_hashes:
        print(f"Skipping duplicate file: {f.name}")
        continue
    seen_hashes.add(h)

    temp = read_csv_safe(f)
    print(f"Loaded {f.name}: {temp.shape}")

    # Schema 1: EM-DAT style catalog (has 'disno.' and 'start year')
    if "disno." in temp.columns and "start year" in temp.columns:
        temp = temp.drop_duplicates(subset=["disno."]).copy()
        lat = pd.to_numeric(temp.get("GEO_LAT"), errors="coerce")
        lon = pd.to_numeric(temp.get("GEO_LON"), errors="coerce")
        if "latitude" in temp.columns:
            lat = lat.fillna(pd.to_numeric(temp["latitude"], errors="coerce"))
        if "longitude" in temp.columns:
            lon = lon.fillna(pd.to_numeric(temp["longitude"], errors="coerce"))

        sy = pd.to_numeric(temp["start year"], errors="coerce")
        sm = pd.to_numeric(temp.get("start month"), errors="coerce").fillna(1).clip(1, 12)
        sd = pd.to_numeric(temp.get("start day"), errors="coerce").fillna(1).clip(1, 28)
        ev_date = pd.to_datetime({"year": sy, "month": sm, "day": sd}, errors="coerce")

        affected = pd.to_numeric(temp.get("total affected"), errors="coerce").fillna(0.0).clip(lower=0.0)
        cpi = pd.to_numeric(temp.get("cpi"), errors="coerce")

        norm_emdat = pd.DataFrame({
            "event_date": ev_date,
            "lat": lat,
            "lon": lon,
            "affected": affected,
            "disaster_subtype": temp.get("disaster subtype", "Flood"),
            "country": temp.get("country", "Unknown"),
            "subregion": temp.get("subregion", "Unknown"),
            "region": temp.get("region", "Unknown"),
            "origin": temp.get("origin", "Unknown"),
            "cpi": cpi,
            "is_emdat": 1,
        })
        emdat_parts.append(norm_emdat)

    # Schema 2: Regional/Admin flood dataset (has 'Country', 'Date', 'GEO_LAT'/'LAT')
    elif "Country" in temp.columns and "Date" in temp.columns:
        lat = pd.to_numeric(temp.get("GEO_LAT"), errors="coerce")
        lon = pd.to_numeric(temp.get("GEO_LON"), errors="coerce")
        if "LAT" in temp.columns:
            lat = lat.fillna(pd.to_numeric(temp["LAT"], errors="coerce"))
        if "LON" in temp.columns:
            lon = lon.fillna(pd.to_numeric(temp["LON"], errors="coerce"))

        ev_date = pd.to_datetime(temp["Date"], errors="coerce")

        direct_aff = pd.to_numeric(temp.get("Directly affected"), errors="coerce").fillna(0.0).clip(lower=0.0)
        indirect_aff = pd.to_numeric(temp.get("Indirectly Affected"), errors="coerce").fillna(0.0).clip(lower=0.0)
        affected = direct_aff + indirect_aff

        norm_reg = pd.DataFrame({
            "event_date": ev_date,
            "lat": lat,
            "lon": lon,
            "affected": affected,
            "disaster_subtype": "Regional Flood",
            "country": temp.get("Country", "Unknown"),
            "subregion": temp.get("Adm1", "Unknown"),
            "region": "Unknown",
            "origin": temp.get("Adm2", "Unknown"),
            "cpi": np.nan,
            "is_emdat": 0,
        })
        regional_parts.append(norm_reg)

all_parts = emdat_parts + regional_parts
df = pd.concat(all_parts, ignore_index=True)
print("Combined normalized shape before cleaning:", df.shape)

# Drop invalid date, future years (>2026), or coordinate rows
df = df.dropna(subset=["event_date", "lat", "lon"]).copy()
df = df[df["event_date"].dt.year.between(1900, 2026)].copy()
df = df[(df["lat"].between(-90, 90)) & (df["lon"].between(-180, 180))].copy()
df = df.sort_values("event_date").reset_index(drop=True)

# Temporal & cyclical features
df["year"] = df["event_date"].dt.year.astype(int)
df["month"] = df["event_date"].dt.month.astype(int)
df["day"] = df["event_date"].dt.day.astype(int)
df["day_of_year"] = df["event_date"].dt.dayofyear.astype(int)
df["sin_month"] = np.sin(2 * np.pi * df["month"] / 12.0)
df["cos_month"] = np.cos(2 * np.pi * df["month"] / 12.0)
df["sin_doy"] = np.sin(2 * np.pi * df["day_of_year"] / 365.25)
df["cos_doy"] = np.cos(2 * np.pi * df["day_of_year"] / 365.25)

# 3D unit-sphere spatial features
lat_rad = np.radians(df["lat"])
lon_rad = np.radians(df["lon"])
df["geo_x"] = np.cos(lat_rad) * np.cos(lon_rad)
df["geo_y"] = np.cos(lat_rad) * np.sin(lon_rad)
df["geo_z"] = np.sin(lat_rad)
df["abs_lat"] = df["lat"].abs()

# Targets from affected
affected = df["affected"].fillna(0.0).clip(lower=0.0)
df["target_reg_log_affected"] = np.log1p(affected)

pos = affected[affected > 0]
q1 = float(pos.quantile(0.33)) if len(pos) > 0 else 100.0
q2 = float(pos.quantile(0.75)) if len(pos) > 0 else 5000.0
q2 = max(q2, q1 + 1.0)

df["target_class_severity"] = np.where(
    affected <= q1, 0,
    np.where(affected <= q2, 1, 2)
).astype(int)

# Encode categorical columns cleanly (codes + frequency + one-hot for low-cardinality)
cat_cols = ["disaster_subtype", "country", "subregion", "region", "origin"]
out_cat_names = ["disaster subtype_code", "country_code", "subregion_code", "region_code", "origin_code"]
extra_cat_cols = []

for raw_c, code_c in zip(cat_cols, out_cat_names):
    s = df[raw_c].fillna("Unknown").astype(str).str.strip()
    s = s.replace("", "Unknown")
    freq = s.value_counts()
    rare = freq[freq < 30].index
    s = s.replace(rare, "Other")
    freq_col = f"{raw_c}_freq"
    df[freq_col] = s.map(s.value_counts(normalize=True)).astype(float)
    extra_cat_cols.append(freq_col)
    if raw_c in ("disaster_subtype", "region"):
        dummies = pd.get_dummies(s, prefix=f"ohe_{raw_c}", dtype=int)
        df = pd.concat([df, dummies], axis=1)
        extra_cat_cols.extend(dummies.columns.tolist())
    df[code_c] = s.astype("category").cat.codes.astype(int)

# Fill CPI with median (if all NaN, fallback to 100.0) + log_cpi
cpi_med = df["cpi"].median()
if pd.isna(cpi_med):
    cpi_med = 100.0
df["cpi"] = df["cpi"].fillna(cpi_med)
df["log_cpi"] = np.log1p(df["cpi"].clip(lower=0.0))

feature_cols = [
    "lat", "lon", "geo_x", "geo_y", "geo_z", "abs_lat",
    "year", "month", "day", "day_of_year",
    "sin_month", "cos_month", "sin_doy", "cos_doy",
    "disaster subtype_code", "country_code", "subregion_code", "region_code", "origin_code",
    "cpi", "log_cpi",
] + extra_cat_cols

final_df = df[feature_cols + ["target_class_severity", "target_reg_log_affected"]].copy()

# Enforce 150,000 row cap
if len(final_df) > 150_000:
    final_df = final_df.tail(150_000).reset_index(drop=True)

Path("processed_data").mkdir(exist_ok=True)
out_path = Path("processed_data/flood_clean.csv")
final_df.to_csv(out_path, index=False)

print("Final shape:", final_df.shape)
print("Remaining nulls:", int(final_df.isnull().sum().sum()))
print("Final columns:", final_df.columns.tolist())
print("Class counts (0=Low, 1=Medium, 2=High):")
print(final_df["target_class_severity"].value_counts().sort_index())