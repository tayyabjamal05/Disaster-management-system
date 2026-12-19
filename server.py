"""
DISASTER AI - Multi-Disaster Intelligence & Prediction System
Backend Server (Flask)

Preserves existing trained models, preprocessing, and datasets.
Exposes RESTful endpoints for frontend dashboard, analytics, and predictions.
"""

import os
import json
import time
import math
from pathlib import Path
from typing import Dict, Any

from dotenv import load_dotenv
import joblib
import numpy as np
import pandas as pd
from flask import Flask, jsonify, request, send_from_directory, send_file, session, redirect
from flask_cors import CORS
from flask_session import Session

from database import engine, init_db, DATABASE_URL
from routes.auth import auth_bp, current_user
from routes.disasters import disasters_bp

BASE_DIR = Path(__file__).resolve().parent
MODELS_DIR = BASE_DIR / "models"
RESULTS_DIR = BASE_DIR / "results"
PROCESSED_DIR = BASE_DIR / "processed_data"
PLOTS_DIR = RESULTS_DIR / "plots"
FRONTEND_DIR = BASE_DIR / "frontend"

# ---------------------------------------------------------------------
# APPLICATION & CONFIGURATION
# ---------------------------------------------------------------------
load_dotenv(BASE_DIR / ".env")

# Static files are served manually by the static_proxy route so that the
# dashboard shell can be protected (instead of Flask's public static route).
app = Flask(__name__, static_folder=None)
CORS(app)

# Security / session configuration (values sourced from environment variables).
# Sessions are stored server-side (filesystem backend); the browser only ever
# receives a signed, HttpOnly session id cookie - no session data is client-side.
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-insecure-change-me")
app.config["SESSION_TYPE"] = "filesystem"
app.config["SESSION_FILE_DIR"] = str(BASE_DIR / ".flask_sessions")
app.config["SESSION_FILE_THRESHOLD"] = 500
app.config["SESSION_PERMANENT"] = False
app.config["SESSION_USE_SIGNER"] = True
# Only rewrite the server-side session file when its contents actually change
# (i.e. sign-in / sign-out). Flask's default is True, which rewrites the
# session file on EVERY request; the filesystem session store
# (cachelib.FileSystemCache) is not safe for concurrent access to a single key
# on Windows, so two concurrent authenticated requests can make one of them
# read a transiently-replaced session file and be rejected as unauthenticated
# (spurious 401). Persisting only on change removes the read/write race.
# Session strength is unchanged: sessions stay server-side, signed and HttpOnly.
app.config["SESSION_REFRESH_EACH_REQUEST"] = False
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true"
Session(app)

# Create relational database tables on startup (idempotent)
init_db()

# Register authentication blueprint (/api/auth/*)
app.register_blueprint(auth_bp)

# Register disaster records CRUD blueprint (/api/disasters/*)
app.register_blueprint(disasters_bp)

# In-memory storage of loaded bundles and prediction logs
BUNDLES: Dict[str, Any] = {}
PREDICTION_HISTORY = []
START_TIME = time.time()

# Disaster metadata and human-friendly configurations
DISASTER_CONFIGS = {
    "earthquakes": {
        "title": "Earthquake Analysis",
        "category": "earthquakes",
        "icon": "activity",
        "class_label": "Severity Category",
        "class_mapping": {
            0: {"label": "Light (< 4.5)", "risk": "Low", "color": "#10b981", "desc": "Minor seismic activity; typically detected by instruments with minimal ground trembling."},
            1: {"label": "Moderate (4.5 - 5.5)", "risk": "Moderate", "color": "#f59e0b", "desc": "Moderate shaking felt widely; minor damage possible to poorly constructed structures."},
            2: {"label": "Strong (>= 5.5)", "risk": "High", "color": "#ef4444", "desc": "Strong seismic tremor capable of structural damage, ground rupture, and widespread disruption."}
        },
        "reg_label": "Richter Magnitude",
        "reg_unit": "M",
        "disclaimer": "Earthquake models assess event magnitude and severity characteristics based on historical seismic sensor telemetry and station geometry. They do not predict exact future timing or location."
    },
    "landslide": {
        "title": "Landslide Hazard Prediction",
        "category": "landslide",
        "icon": "mountain",
        "class_label": "Landslide Hazard Scale",
        "class_mapping": {
            0: {"label": "Small Scale", "risk": "Low", "color": "#10b981", "desc": "Localized minor debris movement, low structural impact, localized debris accumulation."},
            1: {"label": "Medium Scale", "risk": "Moderate", "color": "#f59e0b", "desc": "Significant slope displacement; potential road closures, infrastructure damage, and localized hazard."},
            2: {"label": "Large / Very Large", "risk": "High", "color": "#ef4444", "desc": "Major catastrophic mass wasting, extensive displacement, severe risk to life and regional infrastructure."}
        },
        "reg_label": "Estimated Proximity / Distance Metric",
        "reg_unit": "km (approx)",
        "disclaimer": "Predicts landslide spatial risk magnitude and distance metrics based on geomorphological and climatic trigger parameters."
    },
    "heatwave": {
        "title": "Extreme Heatwave Prediction",
        "category": "heatwave",
        "icon": "sun",
        "class_label": "Thermal Hazard Warning",
        "class_mapping": {
            0: {"label": "Normal / Moderate Thermal State", "risk": "Low", "color": "#10b981", "desc": "Temperatures within expected climatological range; routine hydration and sun exposure guidance."},
            1: {"label": "Heatwave Emergency Alert", "risk": "High", "color": "#ef4444", "desc": "Severe thermal stress threshold exceeded (>= 40°C); elevated risk of heatstroke, dehydration, and energy grid strain."}
        },
        "reg_label": "Peak Forecast Temperature (TMAX)",
        "reg_unit": "°C",
        "disclaimer": "Models evaluate short-term thermal trajectories using preceding 1-2 day temperature lags and 7-day rolling climatic indicators."
    },
    "drought": {
        "title": "Drought Severity Assessment",
        "category": "drought",
        "icon": "cloud-off",
        "class_label": "Drought Severity Class",
        "class_mapping": {
            0: {"label": "Normal / Wet (SPEI3 > -0.5)", "risk": "Normal", "color": "#10b981", "desc": "Adequate soil moisture and precipitation levels; standard agricultural and water resource status."},
            1: {"label": "Mild / Moderate Drought (-1.5 <= SPEI3 <= -0.5)", "risk": "Moderate", "color": "#eab308", "desc": "Initial agricultural dryness; early reservoir depletion and vegetation stress noticeable."},
            2: {"label": "Severe Drought (-2.0 <= SPEI3 < -1.5)", "risk": "High", "color": "#f97316", "desc": "Critical soil moisture deficits; crop stress, reduced water allocations, and mandatory conservation protocols."},
            3: {"label": "Extreme Drought (SPEI3 < -2.0)", "risk": "Critical", "color": "#ef4444", "desc": "Widespread crop failure, acute drinking water shortages, severe ecosystem strain, and disaster declarations."}
        },
        "reg_label": "Standardized Precipitation Evapotranspiration Index (SPEI-3)",
        "reg_unit": "Index",
        "disclaimer": "SPEI-3 quantifies multi-scalar water balance anomalies relative to long-term climatology across 3-month integration windows."
    },
    "flood": {
        "title": "Flood Inundation & Impact Prediction",
        "category": "flood",
        "icon": "droplets",
        "class_label": "Flood Severity Index",
        "class_mapping": {
            0: {"label": "Low Severity / Minor Inundation", "risk": "Low", "color": "#10b981", "desc": "Localized surface ponding and minor waterlogging; low immediate danger to residential areas."},
            1: {"label": "Moderate Severity / Substantial Flooding", "risk": "Moderate", "color": "#f59e0b", "desc": "Riverbank overflow or flash flooding; localized evacuations and road impassability probable."},
            2: {"label": "High / Critical Flood Emergency", "risk": "High", "color": "#ef4444", "desc": "Severe catastrophic inundation; widespread displacement, infrastructure destruction, and emergency response mobilization."}
        },
        "reg_label": "Log Affected Population Metric",
        "reg_unit": "Log(1+N)",
        "disclaimer": "Impact metrics assess historical flood displacement, geo-spatial vulnerability indices, and socioeconomic exposure factors."
    }
}


def load_all_bundles():
    """Load model bundles into memory for high-performance inference."""
    disasters = ["earthquakes", "landslide", "heatwave", "drought", "flood"]
    for d in disasters:
        bundle_file = MODELS_DIR / f"{d}_bundle.joblib"
        if bundle_file.exists():
            try:
                bundle = joblib.load(bundle_file)
                BUNDLES[d] = bundle
                print(f"[Loaded] {d} bundle: {len(bundle.get('features', []))} features, {len(bundle.get('classifiers', {}))} classifiers, {len(bundle.get('regressors', {}))} regressors")
            except Exception as e:
                print(f"[Error loading {d} bundle]: {e}")
        else:
            print(f"[Warning] Bundle not found: {bundle_file}")


load_all_bundles()


# =====================================================================
# STATIC & FRONTEND ROUTES (dashboard is login-protected)
# =====================================================================

def _serve_dashboard_if_authenticated():
    """Serve the protected dashboard shell, or redirect to the login page."""
    if not session.get("user_id"):
        return redirect("/login")
    return send_from_directory(str(FRONTEND_DIR), "index.html")


@app.route("/")
def index():
    """Serve the single page frontend application (login required)."""
    return _serve_dashboard_if_authenticated()


@app.route("/login")
def login():
    """Serve the authentication page. Signed-in users go straight to the dashboard."""
    if session.get("user_id"):
        return redirect("/")
    return send_from_directory(str(FRONTEND_DIR), "login.html")


@app.route("/<path:path>")
def static_proxy(path):
    """Serve public static assets (css, js, images) and protect the SPA fallback."""
    file_path = (FRONTEND_DIR / path).resolve()

    # Only serve files located inside the frontend directory (path traversal guard)
    if FRONTEND_DIR.resolve() in file_path.parents and file_path.is_file():
        # Explicitly requested dashboard shell still requires authentication
        if file_path.name.lower() == "index.html":
            return _serve_dashboard_if_authenticated()
        return send_from_directory(str(FRONTEND_DIR), path)

    # Unknown path -> SPA fallback (dashboard), which requires authentication
    return _serve_dashboard_if_authenticated()


@app.route("/api/results/plots/<filename>")
def get_plot(filename):
    """Serve saved matplotlib evaluation plots (confined to the plots directory)."""
    plot_file = (PLOTS_DIR / filename).resolve()
    # Refuse any path that escapes the plots directory (defense-in-depth).
    if PLOTS_DIR.resolve() in plot_file.parents and plot_file.is_file():
        return send_file(str(plot_file), mimetype="image/png")
    return jsonify({"error": "Plot not found"}), 404


# =====================================================================
# ACCESS CONTROL - protect all application / data API routes
# =====================================================================

# Public API endpoints (no session required): the authentication flow itself
# (signup / login / logout / me) plus the liveness probe. Every other /api route
# - including the admin-only /api/auth/login-history - requires a session.
PUBLIC_API_PATHS = {
    "/api/health",
    "/api/auth/signup",
    "/api/auth/login",
    "/api/auth/logout",
    "/api/auth/me",
}


@app.before_request
def protect_api_routes():
    """Reject unauthenticated access to every data / application API route."""
    path = request.path
    if not path.startswith("/api/"):
        return None
    if path in PUBLIC_API_PATHS:
        return None
    if not session.get("user_id"):
        return jsonify({"error": "Authentication required", "code": "unauthenticated"}), 401
    return None


@app.after_request
def apply_security_headers(response):
    """Attach conservative, non-breaking security headers to every response.

    These are additive hardening headers only - they do not change any API
    payload, status code or frontend behaviour (no CSP is applied because the
    SPA relies on inline handlers and third-party CDNs).
    """
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response



# =====================================================================
# API ENDPOINTS
# =====================================================================

@app.route("/api/health", methods=["GET"])
def health_check():
    """System health check and runtime metrics."""
    uptime_sec = int(time.time() - START_TIME)
    return jsonify({
        "status": "healthy",
        "uptime_seconds": uptime_sec,
        "loaded_models": list(BUNDLES.keys()),
        "total_disaster_categories": len(DISASTER_CONFIGS),
        "total_predictions_served": len(PREDICTION_HISTORY),
        "version": "1.0.0",
        "system": "Disaster AI - Environmental Intelligence Dashboard"
    })


@app.route("/api/dashboard", methods=["GET"])
def get_dashboard_data():
    """Provide high-level aggregated statistics for the main dashboard."""
    # Compute actual row counts from processed clean datasets
    disaster_stats = []
    total_processed_records = 0

    dataset_files = {
        "earthquakes": "earthquakes_clean.csv",
        "landslide": "landslide_clean.csv",
        "heatwave": "heatwave_clean.csv",
        "drought": "drought_clean.csv",
        "flood": "flood_clean.csv",
    }

    # Read classification results to get best F1 and model count
    clf_res_file = RESULTS_DIR / "classification_results.csv"
    reg_res_file = RESULTS_DIR / "regression_results.csv"
    
    clf_df = pd.read_csv(clf_res_file) if clf_res_file.exists() else pd.DataFrame()
    reg_df = pd.read_csv(reg_res_file) if reg_res_file.exists() else pd.DataFrame()

    total_clf_models = len(clf_df["model"].unique()) if not clf_df.empty else 4
    total_reg_models = len(reg_df["model"].unique()) if not reg_df.empty else 4

    for dis_key, cfg in DISASTER_CONFIGS.items():
        fname = dataset_files.get(dis_key)
        fpath = PROCESSED_DIR / fname if fname else None
        rows = 0
        cols = 0
        if fpath and fpath.exists():
            # Quick estimate without reading entire file if large
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    rows = sum(1 for _ in f) - 1
                cols = len(pd.read_csv(fpath, nrows=2).columns)
            except Exception:
                rows = 0
        total_processed_records += rows

        # Best metrics for this disaster
        best_clf = {}
        if not clf_df.empty:
            sub = clf_df[clf_df["disaster"] == dis_key]
            if not sub.empty:
                best_row = sub.sort_values(by="f1_score", ascending=False).iloc[0]
                best_clf = {
                    "model": str(best_row["model"]),
                    "accuracy": float(best_row["accuracy"]),
                    "f1_score": float(best_row["f1_score"])
                }

        best_reg = {}
        if not reg_df.empty:
            sub = reg_df[reg_df["disaster"] == dis_key]
            if not sub.empty:
                best_row = sub.sort_values(by="r2", ascending=False).iloc[0]
                best_reg = {
                    "model": str(best_row["model"]),
                    "r2": float(best_row["r2"]),
                    "mae": float(best_row["mae"])
                }

        bundle_present = dis_key in BUNDLES
        feature_count = len(BUNDLES[dis_key].get("features", [])) if bundle_present else 0

        disaster_stats.append({
            "id": dis_key,
            "name": cfg["title"],
            "category": dis_key,
            "icon": cfg["icon"],
            "dataset_rows": rows,
            "dataset_cols": cols,
            "feature_count": feature_count,
            "models_available": bundle_present,
            "best_classifier": best_clf,
            "best_regressor": best_reg,
            "class_label": cfg["class_label"],
            "reg_label": cfg["reg_label"],
            "disclaimer": cfg["disclaimer"]
        })

    # Recent predictions preview
    recent_activity = PREDICTION_HISTORY[-10:] if PREDICTION_HISTORY else []

    return jsonify({
        "stats": {
            "total_dataset_records": total_processed_records,
            "disaster_categories_count": len(DISASTER_CONFIGS),
            "classification_models_count": total_clf_models,
            "regression_models_count": total_reg_models,
            "total_predictions_run": len(PREDICTION_HISTORY),
        },
        "disasters": disaster_stats,
        "recent_predictions": recent_activity
    })


@app.route("/api/models", methods=["GET"])
def get_models_overview():
    """Return detailed metadata on all loaded models, features, and parameter defaults."""
    models_info = {}
    for dis_key, bundle in BUNDLES.items():
        cfg = DISASTER_CONFIGS.get(dis_key, {})
        models_info[dis_key] = {
            "disaster": dis_key,
            "title": cfg.get("title", dis_key.capitalize()),
            "features": bundle.get("features", []),
            "defaults": bundle.get("defaults", {}),
            "classifiers": list(bundle.get("classifiers", {}).keys()),
            "regressors": list(bundle.get("regressors", {}).keys()),
            "class_mapping": cfg.get("class_mapping", {}),
            "reg_label": cfg.get("reg_label", "Regression Target"),
            "reg_unit": cfg.get("reg_unit", "")
        }
    return jsonify(models_info)


@app.route("/api/results", methods=["GET"])
def get_evaluation_results():
    """Serve actual saved classification & regression metrics and confusion matrices."""
    clf_res_file = RESULTS_DIR / "classification_results.csv"
    reg_res_file = RESULTS_DIR / "regression_results.csv"
    cm_file = RESULTS_DIR / "classification_with_cm.json"

    clf_data = pd.read_csv(clf_res_file).to_dict(orient="records") if clf_res_file.exists() else []
    reg_data = pd.read_csv(reg_res_file).to_dict(orient="records") if reg_res_file.exists() else []
    
    cm_data = []
    if cm_file.exists():
        try:
            with open(cm_file, "r", encoding="utf-8") as f:
                cm_data = json.load(f)
        except Exception as e:
            print("Error loading cm json:", e)

    # List all generated plots
    plots = []
    if PLOTS_DIR.exists():
        for p in PLOTS_DIR.glob("*.png"):
            plots.append({
                "filename": p.name,
                "url": f"/api/results/plots/{p.name}",
                "size_kb": round(p.stat().st_size / 1024, 1)
            })

    return jsonify({
        "classification": clf_data,
        "regression": reg_data,
        "confusion_matrices": cm_data,
        "plots": sorted(plots, key=lambda x: x["filename"])
    })


def normalize_disaster_name(d: str) -> str:
    """Map singular/plural variations to the canonical bundle name."""
    aliases = {
        "earthquake": "earthquakes",
        "earthquakes": "earthquakes",
        "landslide": "landslide",
        "landslides": "landslide",
        "heatwave": "heatwave",
        "heatwaves": "heatwave",
        "flood": "flood",
        "floods": "flood",
        "drought": "drought",
        "droughts": "drought"
    }
    return aliases.get(d.lower(), d.lower())


@app.route("/api/feature-importance/<disaster>", methods=["GET"])
def get_feature_importance(disaster):
    """Extract feature importances for tree-based classifiers and regressors."""
    disaster = normalize_disaster_name(disaster)
    if disaster not in BUNDLES:
        return jsonify({"error": f"Disaster '{disaster}' not loaded"}), 404

    bundle = BUNDLES[disaster]
    features = bundle.get("features", [])
    
    result = {
        "disaster": disaster,
        "classifier_importance": {},
        "regressor_importance": {}
    }

    # Extract from Random Forest Classifier
    rf_clf = bundle.get("classifiers", {}).get("Random Forest")
    if rf_clf and hasattr(rf_clf, "feature_importances_"):
        imps = [float(x) for x in rf_clf.feature_importances_]
        result["classifier_importance"]["Random Forest"] = dict(zip(features, np.round(imps, 4)))

    # Extract from XGBoost Classifier
    xgb_clf = bundle.get("classifiers", {}).get("XGBoost")
    if xgb_clf and hasattr(xgb_clf, "feature_importances_"):
        imps = [float(x) for x in xgb_clf.feature_importances_]
        result["classifier_importance"]["XGBoost"] = dict(zip(features, np.round(imps, 4)))

    # Extract from Random Forest Regressor
    rf_reg = bundle.get("regressors", {}).get("Random Forest Regressor")
    if rf_reg and hasattr(rf_reg, "feature_importances_"):
        imps = [float(x) for x in rf_reg.feature_importances_]
        result["regressor_importance"]["Random Forest Regressor"] = dict(zip(features, np.round(imps, 4)))

    # Extract from XGBoost Regressor
    xgb_reg = bundle.get("regressors", {}).get("XGBoost Regressor")
    if xgb_reg and hasattr(xgb_reg, "feature_importances_"):
        imps = [float(x) for x in xgb_reg.feature_importances_]
        result["regressor_importance"]["XGBoost Regressor"] = dict(zip(features, np.round(imps, 4)))

    return jsonify(result)


# =====================================================================
# DATASET MANAGEMENT ENDPOINTS
# =====================================================================

@app.route("/api/datasets", methods=["GET"])
def list_datasets():
    """List all available datasets in processed and raw directories with metadata."""
    datasets = []

    # 1. Processed Clean Datasets
    if PROCESSED_DIR.exists():
        for f in PROCESSED_DIR.glob("*.csv"):
            try:
                # Read header and count rows
                with open(f, "r", encoding="utf-8") as fp:
                    row_count = sum(1 for _ in fp) - 1
                sample_df = pd.read_csv(f, nrows=5)
                size_mb = round(f.stat().st_size / (1024 * 1024), 2)
                
                # Identify disaster category
                dis_cat = "Unknown"
                for k in DISASTER_CONFIGS:
                    if k in f.name.lower():
                        dis_cat = k
                        break

                datasets.append({
                    "id": f.name,
                    "name": f.name,
                    "category": dis_cat,
                    "type": "Processed (Cleaned & Feature Engineered)",
                    "path": f"processed_data/{f.name}",
                    "rows": row_count,
                    "cols": len(sample_df.columns),
                    "features": sample_df.columns.tolist(),
                    "size_mb": size_mb,
                    "missing_values": 0,
                    "status": "Ready for Training & Inference"
                })
            except Exception as e:
                print(f"Error reading {f.name}: {e}")

    # 2. Raw Source Folders
    raw_mappings = {
        "earthquakes": BASE_DIR / "earthquakes",
        "landslide": BASE_DIR / "landescape",
        "heatwave": BASE_DIR / "hatewave",
        "drought": BASE_DIR / "dragout",
        "flood": BASE_DIR / "flood"
    }

    for dis_cat, folder in raw_mappings.items():
        if folder.exists():
            for f in folder.glob("*.csv"):
                try:
                    size_mb = round(f.stat().st_size / (1024 * 1024), 2)
                    # Sample read to get columns
                    sample_df = pd.read_csv(f, nrows=5, encoding_errors="replace")
                    # Approximate row count for raw
                    with open(f, "rb") as fp:
                        row_count = sum(1 for _ in fp) - 1
                    datasets.append({
                        "id": f.name,
                        "name": f.name,
                        "category": dis_cat,
                        "type": "Raw Historical Observation",
                        "path": f"{folder.name}/{f.name}",
                        "rows": max(row_count, 0),
                        "cols": len(sample_df.columns),
                        "features": sample_df.columns.tolist()[:15],
                        "size_mb": size_mb,
                        "missing_values": "Contains raw NaNs/text",
                        "status": "Archived Raw Source"
                    })
                except Exception as e:
                    print(f"Error reading raw {f.name}: {e}")

    return jsonify({"datasets": datasets})


# Directories a dataset may legitimately be read from (processed + raw sources).
DATASET_ROOTS = [PROCESSED_DIR] + [
    BASE_DIR / name for name in ("earthquakes", "landescape", "hatewave", "dragout", "flood")
]


def _safe_dataset_path(filename):
    """Resolve ``filename`` to a real file *inside* an approved dataset directory.

    Returns a resolved ``Path`` or ``None``. Any name that tries to escape the
    approved directories (e.g. ``../.env``, an absolute path, or a symlink that
    points outside) is rejected - preventing path-traversal / arbitrary file
    reads. Legitimate filenames keep resolving exactly as before.
    """
    if not filename or not isinstance(filename, str):
        return None
    for root in DATASET_ROOTS:
        root_resolved = root.resolve()
        candidate = (root / filename).resolve()
        try:
            candidate.relative_to(root_resolved)
        except ValueError:
            continue  # escapes this root -> skip
        if candidate.is_file():
            return candidate
    return None


@app.route("/api/datasets/preview", methods=["GET"])
def preview_dataset():
    """Return top 20 rows and column schema for a given dataset."""
    filename = request.args.get("name")
    if not filename:
        return jsonify({"error": "Missing 'name' query parameter"}), 400

    # Resolve safely inside the approved dataset directories only.
    target_path = _safe_dataset_path(filename)
    if not target_path:
        return jsonify({"error": f"Dataset '{filename}' not found"}), 404

    try:
        df = pd.read_csv(target_path, nrows=20, encoding_errors="replace")
        
        # Summary metrics
        column_summary = []
        for col in df.columns:
            dtype_str = str(df[col].dtype)
            column_summary.append({
                "name": col,
                "type": dtype_str,
                "sample": str(df[col].iloc[0]) if len(df) > 0 else ""
            })

        return jsonify({
            "name": filename,
            "total_preview_rows": len(df),
            "columns": df.columns.tolist(),
            "column_summary": column_summary,
            "rows": df.fillna("").to_dict(orient="records")
        })
    except Exception as e:
        return jsonify({"error": f"Failed to preview dataset: {str(e)}"}), 500


@app.route("/api/datasets/download", methods=["GET"])
def download_dataset():
    """Download a dataset CSV (confined to the approved dataset directories)."""
    filename = request.args.get("name")
    if not filename:
        return jsonify({"error": "Missing 'name' parameter"}), 400

    target_path = _safe_dataset_path(filename)
    if not target_path:
        return jsonify({"error": f"Dataset '{filename}' not found"}), 404

    return send_file(str(target_path), as_attachment=True, download_name=filename)


# =====================================================================
# INFERENCE PIPELINE & CORE PREDICTION ENGINE
# =====================================================================

def enrich_engineered_features(disaster: str, row_data: dict, raw_inputs: dict):
    """
    Dynamically compute engineered features from raw user inputs when not
    explicitly supplied, ensuring live inference matches clean_*.py pipelines.
    """
    def has_raw(key):
        v = raw_inputs.get(key)
        return v is not None and v != ""

    # Temporal cyclical features
    if "month" in row_data:
        m = row_data["month"]
        if not has_raw("sin_month") and "sin_month" in row_data:
            row_data["sin_month"] = math.sin(2 * math.pi * m / 12.0)
        if not has_raw("cos_month") and "cos_month" in row_data:
            row_data["cos_month"] = math.cos(2 * math.pi * m / 12.0)

    if "day_of_year" in row_data:
        doy = row_data["day_of_year"]
        if not has_raw("sin_doy") and "sin_doy" in row_data:
            row_data["sin_doy"] = math.sin(2 * math.pi * doy / 365.25)
        if not has_raw("cos_doy") and "cos_doy" in row_data:
            row_data["cos_doy"] = math.cos(2 * math.pi * doy / 365.25)

    if "hour" in row_data:
        hr = row_data["hour"]
        if not has_raw("sin_hour") and "sin_hour" in row_data:
            row_data["sin_hour"] = math.sin(2 * math.pi * hr / 24.0)
        if not has_raw("cos_hour") and "cos_hour" in row_data:
            row_data["cos_hour"] = math.cos(2 * math.pi * hr / 24.0)

    # 3D Spatial coordinates
    lat_key = "latitude" if "latitude" in row_data else ("lat" if "lat" in row_data else None)
    lon_key = "longitude" if "longitude" in row_data else ("lon" if "lon" in row_data else None)
    if lat_key and lon_key:
        lat_rad = math.radians(row_data[lat_key])
        lon_rad = math.radians(row_data[lon_key])
        if not has_raw("geo_x") and "geo_x" in row_data:
            row_data["geo_x"] = math.cos(lat_rad) * math.cos(lon_rad)
        if not has_raw("geo_y") and "geo_y" in row_data:
            row_data["geo_y"] = math.cos(lat_rad) * math.sin(lon_rad)
        if not has_raw("geo_z") and "geo_z" in row_data:
            row_data["geo_z"] = math.sin(lat_rad)
        if not has_raw("abs_lat") and "abs_lat" in row_data:
            row_data["abs_lat"] = abs(row_data[lat_key])

    # Disaster-specific engineered features
    if disaster == "earthquakes":
        if not has_raw("log_depth") and "log_depth" in row_data:
            row_data["log_depth"] = math.log1p(max(0.0, row_data.get("depth", 0.0)))
        if not has_raw("log_nst") and "log_nst" in row_data:
            row_data["log_nst"] = math.log1p(max(0.0, row_data.get("nst", 0.0)))
        if not has_raw("nst_gap_ratio") and "nst_gap_ratio" in row_data:
            row_data["nst_gap_ratio"] = row_data.get("nst", 0.0) / (row_data.get("gap", 0.0) + 1.0)
    elif disaster == "heatwave":
        if not has_raw("temp_range_lag1") and "temp_range_lag1" in row_data:
            row_data["temp_range_lag1"] = row_data.get("tmax_lag1", 0.0) - row_data.get("tmin_lag1", 0.0)
        if not has_raw("tmax_roll3_mean") and "tmax_roll3_mean" in row_data:
            row_data["tmax_roll3_mean"] = (
                row_data.get("tmax_lag1", 0.0) + row_data.get("tmax_lag2", 0.0) + row_data.get("tmax_roll7_mean", 0.0)
            ) / 3.0
        if not has_raw("tmax_roll14_mean") and "tmax_roll14_mean" in row_data:
            row_data["tmax_roll14_mean"] = row_data.get("tmax_roll7_mean", 0.0)
    elif disaster == "drought":
        if not has_raw("water_bal_1") and "water_bal_1" in row_data:
            row_data["water_bal_1"] = row_data.get("SPEI1", 0.0) - row_data.get("SPI1", 0.0)
        if not has_raw("water_bal_6") and "water_bal_6" in row_data:
            row_data["water_bal_6"] = row_data.get("SPEI6", 0.0) - row_data.get("SPI6", 0.0)
        if not has_raw("water_bal_12") and "water_bal_12" in row_data:
            row_data["water_bal_12"] = row_data.get("SPEI12", 0.0) - row_data.get("SPI12", 0.0)
        if not has_raw("spei_trend_1_6") and "spei_trend_1_6" in row_data:
            row_data["spei_trend_1_6"] = row_data.get("SPEI1", 0.0) - row_data.get("SPEI6", 0.0)
        if not has_raw("spi_trend_1_3") and "spi_trend_1_3" in row_data:
            row_data["spi_trend_1_3"] = row_data.get("SPI1", 0.0) - row_data.get("SPI3", 0.0)
        if not has_raw("spi_trend_3_6") and "spi_trend_3_6" in row_data:
            row_data["spi_trend_3_6"] = row_data.get("SPI3", 0.0) - row_data.get("SPI6", 0.0)
        if not has_raw("spi_mean_1_6") and "spi_mean_1_6" in row_data:
            row_data["spi_mean_1_6"] = 0.5 * (row_data.get("SPI1", 0.0) + row_data.get("SPI6", 0.0))
        if not has_raw("spei_mean_1_6") and "spei_mean_1_6" in row_data:
            row_data["spei_mean_1_6"] = 0.5 * (row_data.get("SPEI1", 0.0) + row_data.get("SPEI6", 0.0))
    elif disaster == "flood":
        if not has_raw("log_cpi") and "log_cpi" in row_data:
            row_data["log_cpi"] = math.log1p(max(0.0, row_data.get("cpi", 0.0)))


def execute_prediction(disaster: str, input_features: dict, clf_model_name: str = None, reg_model_name: str = None):
    """
    Core prediction pipeline applying exact training features, defaults,
    encoders, scalers, and trained model objects.
    """
    disaster = normalize_disaster_name(disaster)
    if disaster not in BUNDLES:
        raise ValueError(f"Disaster '{disaster}' models are not loaded or unavailable.")

    bundle = BUNDLES[disaster]
    expected_features = bundle.get("features", [])
    defaults = bundle.get("defaults", {})
    classifiers = bundle.get("classifiers", {})
    regressors = bundle.get("regressors", {})
    cfg = DISASTER_CONFIGS.get(disaster, {})

    # Construct input row ensuring feature order and defaults
    row_data = {}
    for col in expected_features:
        val = input_features.get(col)
        if val is None or val == "":
            val = defaults.get(col, 0.0)
        try:
            row_data[col] = float(val)
        except (ValueError, TypeError):
            row_data[col] = defaults.get(col, 0.0)

    # Compute engineered features dynamically from raw inputs
    enrich_engineered_features(disaster, row_data, input_features)

    input_df = pd.DataFrame([row_data], columns=expected_features)

    # 1. Classification
    if not clf_model_name or clf_model_name not in classifiers:
        # Default to best ensemble (Random Forest or XGBoost)
        clf_model_name = "Random Forest" if "Random Forest" in classifiers else list(classifiers.keys())[0]

    clf = classifiers[clf_model_name]
    class_pred = int(clf.predict(input_df)[0])

    probabilities = {}
    if hasattr(clf, "predict_proba"):
        try:
            raw_probs = clf.predict_proba(input_df)[0]
            for idx, prob in enumerate(raw_probs):
                probabilities[idx] = round(float(prob), 4)
        except Exception as e:
            print("Probability error:", e)

    # 2. Regression
    if not reg_model_name or reg_model_name not in regressors:
        reg_model_name = "Random Forest Regressor" if "Random Forest Regressor" in regressors else list(regressors.keys())[0]

    reg = regressors[reg_model_name]
    raw_reg_pred = float(reg.predict(input_df)[0])

    # 3. Domain-Specific Interpretations & Risk Mapping
    class_meta = cfg.get("class_mapping", {}).get(class_pred, {
        "label": f"Class {class_pred}",
        "risk": "Unknown",
        "color": "#64748b",
        "desc": "Prediction computed."
    })

    # Regression specific formatting
    transformed_reg = round(raw_reg_pred, 4)
    extra_reg_details = {}

    if disaster == "flood":
        # Raw reg is log(1 + affected), transform back to estimated people
        est_people = max(0, int(np.expm1(raw_reg_pred)))
        extra_reg_details = {
            "log_affected_raw": transformed_reg,
            "estimated_affected_people": est_people,
            "formatted": f"{est_people:,} affected individuals (est.)"
        }
    elif disaster == "earthquakes":
        # Raw reg is Richter magnitude
        extra_reg_details = {
            "richter_magnitude": transformed_reg,
            "formatted": f"M {transformed_reg:.2f} Richter Magnitude"
        }
    elif disaster == "heatwave":
        # Raw reg is TMAX in Celsius, also provide Fahrenheit
        t_c = transformed_reg
        t_f = round(t_c * 9.0 / 5.0 + 32.0, 2)
        extra_reg_details = {
            "tmax_celsius": t_c,
            "tmax_fahrenheit": t_f,
            "formatted": f"{t_c:.1f} °C ({t_f:.1f} °F)"
        }
    elif disaster == "drought":
        # Raw reg is SPEI-3 index
        extra_reg_details = {
            "spei3_index": transformed_reg,
            "formatted": f"SPEI-3: {transformed_reg:+.2f}"
        }
    elif disaster == "landslide":
        # Raw reg is log distance
        est_km = max(0.0, round(float(np.expm1(raw_reg_pred)), 2))
        extra_reg_details = {
            "log_distance_raw": transformed_reg,
            "estimated_proximity_km": est_km,
            "formatted": f"{est_km:.2f} km proximity radius"
        }

    # Calculate an overall composite Risk Score (0-100)
    risk_score = 0
    if probabilities:
        # Weighted risk score based on high-risk class probabilities
        max_class = max(probabilities.keys()) if probabilities else 1
        if max_class > 0:
            weighted = sum(idx * prob for idx, prob in probabilities.items())
            risk_score = int(round((weighted / max_class) * 100))
    else:
        # Fallback to direct class mapping
        mapping_scores = {0: 25, 1: 55, 2: 85, 3: 95}
        risk_score = mapping_scores.get(class_pred, 50)

    prediction_result = {
        "disaster": disaster,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "classification": {
            "model_used": clf_model_name,
            "predicted_class": class_pred,
            "label": class_meta["label"],
            "risk_level": class_meta["risk"],
            "badge_color": class_meta["color"],
            "description": class_meta["desc"],
            "probabilities": probabilities,
            "risk_score": risk_score
        },
        "regression": {
            "model_used": reg_model_name,
            "target_label": cfg.get("reg_label", "Continuous Metric"),
            "target_unit": cfg.get("reg_unit", ""),
            "raw_value": transformed_reg,
            "details": extra_reg_details
        },
        "input_features": row_data,
        "disclaimer": cfg.get("disclaimer", "")
    }

    # Save to in-memory prediction history
    PREDICTION_HISTORY.append({
        "disaster": disaster,
        "timestamp": prediction_result["timestamp"],
        "class_label": class_meta["label"],
        "risk_level": class_meta["risk"],
        "reg_formatted": extra_reg_details.get("formatted", str(transformed_reg))
    })

    return prediction_result


@app.route("/api/predict/<disaster>", methods=["POST"])
def predict_disaster(disaster):
    """Generic prediction endpoint for all 5 disaster categories."""
    disaster = normalize_disaster_name(disaster)
    if disaster not in DISASTER_CONFIGS:
        return jsonify({"error": f"Unknown disaster category '{disaster}'"}), 400

    payload = request.get_json(force=True, silent=True) or {}
    input_features = payload.get("features", payload)
    clf_model = payload.get("clf_model")
    reg_model = payload.get("reg_model")

    start_infer = time.time()
    try:
        result = execute_prediction(
            disaster=disaster,
            input_features=input_features,
            clf_model_name=clf_model,
            reg_model_name=reg_model
        )
        result["inference_time_ms"] = round((time.time() - start_infer) * 1000, 2)
        return jsonify(result)
    except Exception as e:
        return jsonify({
            "error": "Prediction generation failed",
            "details": str(e),
            "disaster": disaster
        }), 500


@app.route("/api/predict/batch", methods=["POST"])
def batch_prediction():
    """Batch prediction from CSV upload."""
    if "file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400

    disaster = request.form.get("disaster")
    if not disaster or disaster not in DISASTER_CONFIGS:
        return jsonify({"error": f"Invalid or missing disaster parameter"}), 400

    file = request.files["file"]
    try:
        df = pd.read_csv(file)
        if len(df) > 500:
            df = df.head(500)  # Safe batch limit

        results = []
        for _, row in df.iterrows():
            pred = execute_prediction(disaster, row.to_dict())
            results.append({
                "class_prediction": pred["classification"]["label"],
                "risk_level": pred["classification"]["risk_level"],
                "reg_metric": pred["regression"]["details"].get("formatted", str(pred["regression"]["raw_value"]))
            })

        df["Prediction_Class"] = [r["class_prediction"] for r in results]
        df["Risk_Level"] = [r["risk_level"] for r in results]
        df["Regression_Output"] = [r["reg_metric"] for r in results]

        # Convert back to JSON preview
        return jsonify({
            "disaster": disaster,
            "processed_rows": len(df),
            "preview": df.head(20).fillna("").to_dict(orient="records")
        })
    except Exception as e:
        return jsonify({"error": f"Batch prediction error: {str(e)}"}), 500


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    print(f"==================================================")
    print(f"DISASTER AI Server Running on http://127.0.0.1:{port}")
    print(f"Loaded disaster models: {list(BUNDLES.keys())}")
    print(f"Serving frontend from: {FRONTEND_DIR}")
    print(f"Database: {DATABASE_URL}")
    print(f"Auth: secure server-side sessions enabled")
    print(f"==================================================")
    app.run(host="0.0.0.0", port=port, debug=False)
