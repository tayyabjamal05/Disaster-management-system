"""
DISASTER AI - STEP 8 PHASE 4: Live Flask API verification
=========================================================
Drives the *running* server (http://127.0.0.1:5000) over HTTP and verifies that
every prediction surface still works after the Phase 4 integration, that the two
integrated candidates are actually served, and that endpoints / response schemas
are unchanged.

Run with the server already up:  python step8_phase4_live_verify.py
Writes a machine-readable result to results/step8_phase4/live_verify.json.
"""

import io
import json
import uuid
from pathlib import Path

import requests

BASE = "http://127.0.0.1:5000"
OUT = Path("results") / "step8_phase4"
DISASTERS = ["earthquakes", "landslide", "heatwave", "drought", "flood"]
REQUIRED_CLF_KEYS = {"Logistic Regression", "Decision Tree", "Random Forest", "XGBoost"}
REQUIRED_REG_KEYS = {"Linear Regression", "Decision Tree Regressor",
                     "Random Forest Regressor", "XGBoost Regressor"}

PASS = 0
FAIL = 0
RESULTS = []


def rec(name, ok, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
    else:
        FAIL += 1
    RESULTS.append({"name": name, "ok": bool(ok), "detail": str(detail)})
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  -- {detail}" if detail else ""))


def schema_ok(payload):
    """Return (ok, missing) for the canonical prediction response schema."""
    missing = []
    for key in ["disaster", "timestamp", "classification", "regression",
                "input_features", "disclaimer"]:
        if key not in payload:
            missing.append(key)
    cls = payload.get("classification", {})
    for key in ["model_used", "predicted_class", "label", "risk_level",
                "badge_color", "description", "probabilities", "risk_score"]:
        if key not in cls:
            missing.append(f"classification.{key}")
    reg = payload.get("regression", {})
    for key in ["model_used", "target_label", "target_unit", "raw_value", "details"]:
        if key not in reg:
            missing.append(f"regression.{key}")
    return (not missing), missing


def login(session):
    """Sign in with the demo analyst account, else create a throwaway account."""
    r = session.post(BASE + "/api/auth/login",
                     json={"email": "demo.analyst@disaster.ai", "password": "DemoPass123!"})
    if r.status_code == 200:
        return "demo.analyst", r
    email = f"phase4_{uuid.uuid4().hex[:8]}@disaster.ai"
    r2 = session.post(BASE + "/api/auth/signup",
                      json={"email": email, "password": "Str0ngPassw0rd!", "full_name": "Phase Four"})
    return f"signup:{email}", r2


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    s = requests.Session()

    print("=== DISASTER AI - STEP 8 PHASE 4 LIVE API VERIFICATION ===")

    print("\n--- 0. Public health ---")
    r = s.get(BASE + "/api/health")
    j = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    rec("GET /api/health -> 200", r.status_code == 200, f"got {r.status_code}")
    loaded = j.get("loaded_models") if isinstance(j, dict) else None
    rec("health reports 5 loaded models", isinstance(loaded, list) and len(loaded) == 5,
        f"loaded_models={loaded}")

    print("\n--- 1. Authentication ---")
    who, resp = login(s)
    rec("authenticated session established", resp.status_code in (200, 201),
        f"{who} -> {resp.status_code}")

    print("\n--- 2. Unauthenticated prediction is rejected ---")
    anon = requests.Session()
    r = anon.post(BASE + "/api/predict/flood", json={"features": {}})
    rec("POST /api/predict/flood unauthenticated -> 401", r.status_code == 401,
        f"got {r.status_code}")

    print("\n--- 3. Model catalog unchanged ---")
    r = s.get(BASE + "/api/models")
    catalog = r.json() if r.status_code == 200 else {}
    rec("GET /api/models -> 200", r.status_code == 200, f"got {r.status_code}")
    models = catalog.get("models", catalog) if isinstance(catalog, dict) else {}
    # /api/models returns a list under 'models' or a dict keyed by disaster
    entries = models if isinstance(models, list) else list(models.values())
    found = {}
    for e in entries:
        if isinstance(e, dict) and e.get("disaster"):
            found[e["disaster"]] = e
    for d in DISASTERS:
        entry = found.get(d)
        ok = bool(entry) and set(entry.get("classifiers", [])) == REQUIRED_CLF_KEYS \
            and set(entry.get("regressors", [])) == REQUIRED_REG_KEYS
        rec(f"{d}: 4 classifier + 4 regressor slots preserved", ok,
            f"clf={entry.get('classifiers') if entry else None}")

    print("\n--- 4. Default prediction for every disaster (all 5) ---")
    default_preds = {}
    for d in DISASTERS:
        r = s.post(BASE + f"/api/predict/{d}", json={"features": {}})
        ok = r.status_code == 200
        payload = r.json() if ok else {}
        default_preds[d] = payload
        rec(f"POST /api/predict/{d} (defaults) -> 200", ok, f"got {r.status_code}")
        if ok:
            sok, missing = schema_ok(payload)
            rec(f"{d}: response schema complete", sok, f"missing={missing}")
            rec(f"{d}: regression raw_value numeric",
                isinstance(payload.get("regression", {}).get("raw_value"), (int, float)),
                f"raw={payload.get('regression', {}).get('raw_value')}")

    print("\n--- 5. Earthquake integrated candidate (XGBoost slot) ---")
    r = s.post(BASE + "/api/predict/earthquake",
               json={"features": {}, "clf_model": "XGBoost"})
    ok = r.status_code == 200
    p = r.json() if ok else {}
    rec("earthquake clf_model=XGBoost -> 200", ok, f"got {r.status_code}")
    rec("earthquake XGBoost is the model actually used",
        ok and p.get("classification", {}).get("model_used") == "XGBoost",
        f"model_used={p.get('classification', {}).get('model_used')}")
    probs = p.get("classification", {}).get("probabilities", {}) if ok else {}
    if probs:
        total = round(sum(probs.values()), 3)
        rec("earthquake XGBoost probabilities present (3 classes)", len(probs) == 3,
            f"probs={probs}")
        rec("earthquake XGBoost probabilities ~ sum to 1", abs(total - 1.0) < 0.02,
            f"sum={total}")
    # compare against the retained Random Forest slot
    r_rf = s.post(BASE + "/api/predict/earthquake",
                  json={"features": {}, "clf_model": "Random Forest"})
    rec("earthquake retained Random Forest slot still serves -> 200",
        r_rf.status_code == 200, f"got {r_rf.status_code}")

    print("\n--- 6. Heatwave integrated candidate (Random Forest slot, default) ---")
    r = s.post(BASE + "/api/predict/heatwave", json={"features": {}})
    ok = r.status_code == 200
    p = r.json() if ok else {}
    rec("heatwave default prediction -> 200", ok, f"got {r.status_code}")
    rec("heatwave default model is Random Forest (integrated candidate)",
        ok and p.get("classification", {}).get("model_used") == "Random Forest",
        f"model_used={p.get('classification', {}).get('model_used')}")

    print("\n--- 7. Feature importance (incl. wrapped XGBoost) ---")
    r = s.get(BASE + "/api/feature-importance/earthquakes")
    ok = r.status_code == 200
    fi = r.json() if ok else {}
    rec("GET /api/feature-importance/earthquakes -> 200", ok, f"got {r.status_code}")
    clf_imp = fi.get("classifier_importance", {}) if ok else {}
    rec("XGBoost (wrapped) feature importances exposed",
        "XGBoost" in clf_imp and len(clf_imp.get("XGBoost", {})) == 22,
        f"xgb_features={len(clf_imp.get('XGBoost', {}))}")
    rec("Random Forest importances still exposed", "Random Forest" in clf_imp)
    rec("regressor importances still exposed",
        len(fi.get("regressor_importance", {})) >= 1,
        f"regressors={list(fi.get('regressor_importance', {}).keys())}")

    print("\n--- 8. Batch prediction (CSV) ---")
    csv_earth = "latitude,longitude,depth\n35.0,139.0,30.0\n-20.0,-70.0,110.0\n"
    r = s.post(BASE + "/api/predict/batch",
               data={"disaster": "earthquakes"},
               files={"file": ("batch.csv", io.BytesIO(csv_earth.encode()), "text/csv")})
    ok = r.status_code == 200
    p = r.json() if ok else {}
    rec("POST /api/predict/batch (earthquakes, 2 rows) -> 200", ok, f"got {r.status_code}")
    rec("batch processed_rows == 2", ok and p.get("processed_rows") == 2,
        f"processed_rows={p.get('processed_rows')}")
    preview = p.get("preview", []) if ok else []
    rec("batch preview carries Prediction_Class / Risk_Level",
        bool(preview) and all(k in preview[0] for k in ("Prediction_Class", "Risk_Level", "Regression_Output")),
        f"keys={list(preview[0].keys()) if preview else None}")

    csv_heat = "LATITUDE,LONGITUDE,ELEVATION\n40.0,-3.0,600.0\n"
    r = s.post(BASE + "/api/predict/batch",
               data={"disaster": "heatwave"},
               files={"file": ("batch.csv", io.BytesIO(csv_heat.encode()), "text/csv")})
    rec("POST /api/predict/batch (heatwave) -> 200", r.status_code == 200,
        f"got {r.status_code}")

    print("\n--- 9. Invalid / edge-case input handling ---")
    r = s.post(BASE + "/api/predict/volcano", json={"features": {}})
    rec("unknown disaster -> 400", r.status_code == 400, f"got {r.status_code}")

    r = s.post(BASE + "/api/predict/batch", data={"disaster": "earthquakes"})
    rec("batch without file -> 400", r.status_code == 400, f"got {r.status_code}")

    r = s.post(BASE + "/api/predict/batch",
               data={"disaster": "volcano"},
               files={"file": ("b.csv", io.BytesIO(b"a\n1\n"), "text/csv")})
    rec("batch unknown disaster -> 400", r.status_code == 400, f"got {r.status_code}")

    # non-numeric + unknown feature names: must be handled gracefully (defaults), not crash
    r = s.post(BASE + "/api/predict/flood",
               json={"features": {"latitude": "not-a-number", "totally_unknown_feature": 123}})
    ok = r.status_code == 200
    rec("malformed feature values handled gracefully -> 200", ok, f"got {r.status_code}")
    if ok:
        sok, missing = schema_ok(r.json())
        rec("malformed-input response still schema-complete", sok, f"missing={missing}")

    # malformed JSON body
    r = s.post(BASE + "/api/predict/flood", data="{not json",
               headers={"Content-Type": "application/json"})
    rec("malformed JSON body handled -> 200 (defaults)", r.status_code == 200,
        f"got {r.status_code}")

    print("\n--- 10. Explicit model selection for every slot (earthquake) ---")
    for model in ["Logistic Regression", "Decision Tree", "Random Forest", "XGBoost"]:
        r = s.post(BASE + "/api/predict/earthquake",
                   json={"features": {}, "clf_model": model,
                         "reg_model": "Random Forest Regressor"})
        ok = r.status_code == 200 and r.json().get("classification", {}).get("model_used") == model
        rec(f"earthquake clf_model='{model}' served", ok, f"got {r.status_code}")

    summary = {"pass": PASS, "fail": FAIL, "results": RESULTS,
               "default_predictions_ok": {d: bool(default_preds.get(d)) for d in DISASTERS}}
    (OUT / "live_verify.json").write_text(json.dumps(summary, indent=2))
    print(f"\n=== RESULT: {PASS} passed, {FAIL} failed ===")
    print(f"    -> {OUT/'live_verify.json'}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
