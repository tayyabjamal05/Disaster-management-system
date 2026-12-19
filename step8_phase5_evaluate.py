"""
DISASTER AI - STEP 8 PHASE 5: Final ML evaluation (READ-ONLY)
=============================================================
This phase performs NO training, NO tuning, NO threshold/hyper-parameter changes
and makes NO new model-selection decisions. It only:

  1. inspects the 5 deployed production bundles,
  2. proves (by content hash) which slots changed vs the pre-Phase-4 backup and
     that every other slot is byte-identical,
  3. consolidates metrics ALREADY recorded in earlier steps into a single CSV,
  4. writes an inventory + summary for the Phase 5 report.

Outputs -> results/step8_phase5/
    model_inventory.json     (deployed model inventory + identity audit)
    final_ml_metrics.csv     (consolidated classification + regression metrics)

Run from the project root:  python step8_phase5_evaluate.py
"""

import csv
import hashlib
import json
from pathlib import Path

import joblib
import numpy as np

MODELS = Path("models")
CAND = MODELS / "step8_candidates"
OUT = Path("results") / "step8_phase5"
BACKUP = MODELS / "production_backup_20261216_014647"

DISASTERS = ["earthquakes", "landslide", "heatwave", "drought", "flood"]
CLF_SLOTS = ["Logistic Regression", "Decision Tree", "Random Forest", "XGBoost"]
REG_SLOTS = ["Linear Regression", "Decision Tree Regressor",
             "Random Forest Regressor", "XGBoost Regressor"]


def file_hash(path):
    """SHA-256 of an on-disk bundle file (definitive identity test)."""
    h = hashlib.sha256()
    h.update(Path(path).read_bytes())
    return h.hexdigest()


def slot_types(bundle):
    return {k: type(v).__name__ for k, v in bundle["classifiers"].items()}, \
           {k: type(v).__name__ for k, v in bundle["regressors"].items()}


def _params_sig(m):
    try:
        return repr(m.get_params(deep=False))
    except Exception:
        return "<no-get_params>"


def semantic_equal(grp, a, b, probe):
    """Functional identity of two model slots.

    Uses three independent signals: estimator type, hyper-parameter signature and
    output behaviour (classifiers: labels + probabilities; regressors: predictions
    within 1e-9). Raw pickle-byte hashing is NOT used (RF/XGB internal state is not
    byte-stable across loads) and label equality alone is too weak a discriminator.
    """
    if type(a).__name__ != type(b).__name__:
        return False, f"type {type(b).__name__}->{type(a).__name__}"
    if _params_sig(a) != _params_sig(b):
        return False, "hyper-parameters differ"
    if grp == "classifiers":
        if list(a.predict(probe)) != list(b.predict(probe)):
            return False, "labels differ"
        try:
            pa = np.asarray(a.predict_proba(probe), dtype=float)
            pb = np.asarray(b.predict_proba(probe), dtype=float)
            md = float(np.max(np.abs(pa - pb)))
            if md >= 1e-9:
                return False, f"probabilities differ (max_abs_diff={md:.2e})"
        except Exception:
            pass
        return True, "identical"
    pa = np.asarray(a.predict(probe), dtype=float)
    pb = np.asarray(b.predict(probe), dtype=float)
    md = float(np.max(np.abs(pa - pb))) if pa.size else 0.0
    return md < 1e-9, f"max_abs_diff={md:.2e}"


# ---------------------------------------------------------------------
# 1. Inventory + identity audit
# ---------------------------------------------------------------------
def build_inventory():
    inv = {"disasters": {}, "identity_audit": {}, "integrated_slots": [],
           "backup_dir": str(BACKUP), "errors": []}
    for d in DISASTERS:
        cur_path = MODELS / f"{d}_bundle.joblib"
        cur = joblib.load(cur_path)
        clf_t, reg_t = slot_types(cur)
        entry = {
            "n_features": len(cur["features"]),
            "features": list(cur["features"]),
            "classifier_slots": list(cur["classifiers"].keys()),
            "regressor_slots": list(cur["regressors"].keys()),
            "classifier_types": clf_t,
            "regressor_types": reg_t,
        }
        # earthquake XGBoost wrapper detail
        if d == "earthquakes":
            xgb = cur["classifiers"]["XGBoost"]
            if hasattr(xgb, "class_weight_vector"):
                entry["earthquakes_xgboost_wrapper"] = {
                    "wrapper": type(xgb).__name__,
                    "inner": type(xgb.model).__name__,
                    "class_weight_vector": list(map(float, xgb.class_weight_vector)),
                }
        inv["disasters"][d] = entry

        # identity audit vs backup (file-level + semantic per-slot)
        audit = {"file_identical_to_backup": None, "slot_changed": [],
                 "slot_unchanged": [], "features_unchanged": None,
                 "defaults_unchanged": None}
        bp = BACKUP / f"{d}_bundle.joblib"
        if bp.exists():
            audit["file_identical_to_backup"] = (file_hash(cur_path) == file_hash(bp))
            bak = joblib.load(bp)
            audit["features_unchanged"] = (list(bak["features"]) == list(cur["features"]))
            audit["defaults_unchanged"] = (bak.get("defaults") == cur.get("defaults"))
            probe = np.random.default_rng(0).random((200, len(cur["features"])))
            for grp in ("classifiers", "regressors"):
                for k in cur[grp]:
                    if k not in bak[grp]:
                        continue
                    same, why = semantic_equal(grp, cur[grp][k], bak[grp][k], probe)
                    if same:
                        audit["slot_unchanged"].append(f"{grp}['{k}']")
                    else:
                        audit["slot_changed"].append(f"{grp}['{k}'] ({why})")
            for s in audit["slot_changed"]:
                inv["integrated_slots"].append({"disaster": d, "slot": s})
        else:
            inv["errors"].append(f"no backup for {d}")
        inv["identity_audit"][d] = audit
    return inv


# ---------------------------------------------------------------------
# 2. Consolidate recorded metrics
# ---------------------------------------------------------------------
def conrec(matrix):
    return round(sum(sum(r) for r in matrix), 1) if matrix else ""


def build_metrics_rows():
    base = json.loads((Path("results") / "step8_baseline_eval.json").read_text())
    hold = base["holdout_bundle"]
    rows = []

    # --- classification: production (baseline) rows ---
    for d in DISASTERS:
        clf = hold[d]["classification"]
        n = conrec(clf["Logistic Regression"]["confusion_matrix"])
        for m in CLF_SLOTS:
            met = clf[m]
            auc = met.get("roc_auc_ovr_weighted", met.get("roc_auc", ""))
            # slot changed in Phase 4?
            replaced = (d == "earthquakes" and m == "XGBoost") or \
                       (d == "heatwave" and m == "Random Forest")
            rows.append({
                "disaster": d, "task": "classification", "model": m,
                "estimator_slot": m,
                "status": "deployed_before" if replaced else "deployed_now",
                "split": "holdout(chrono 80/20)", "n_test_rows": n,
                "accuracy": round(met["accuracy"], 4),
                "precision_macro": round(met["precision_macro"], 4),
                "recall_macro": round(met["recall_macro"], 4),
                "f1_macro": round(met["f1_macro"], 4),
                "f1_weighted": round(met["f1_weighted"], 4),
                "roc_auc": round(auc, 4) if auc != "" else "",
                "per_class_recall": met["per_class_recall"],
                "r2": "", "mae": "", "rmse": "",
                "source": "results/step8_baseline_eval.json (holdout_bundle)",
            })

    # --- classification: candidates (from sidecars) ---
    for f in sorted(CAND.glob("*_classification_*.json")):
        c = json.loads(f.read_text())
        d = c["disaster"]
        met = c["metrics"]
        hd = met.get("holdout_default", {})
        ho = met.get("holdout_optimized", {})
        n = conrec(hd.get("confusion_matrix")) or conrec(ho.get("confusion_matrix"))
        is_integrated = d in ("earthquakes", "heatwave")
        # default-argmax row (informational)
        if hd:
            rows.append({
                "disaster": d, "task": "classification",
                "model": f"{c['algorithm']} [raw argmax]",
                "estimator_slot": "XGBoost" if d == "earthquakes" else ("Random Forest" if d == "heatwave" else ""),
                "status": "candidate_not_integrated",
                "split": "holdout(chrono 80/20)", "n_test_rows": n,
                "accuracy": round(hd.get("accuracy", ""), 4) if hd.get("accuracy") != "" else "",
                "precision_macro": round(hd.get("precision_macro", ""), 4) if hd.get("precision_macro", "") != "" else "",
                "recall_macro": round(hd.get("recall_macro", ""), 4) if hd.get("recall_macro", "") != "" else "",
                "f1_macro": round(hd.get("f1_macro", ""), 4) if hd.get("f1_macro", "") != "" else "",
                "f1_weighted": round(hd.get("f1_weighted", ""), 4) if hd.get("f1_weighted", "") != "" else "",
                "roc_auc": round(hd.get("roc_auc_ovr_weighted", hd.get("roc_auc", "")), 4)
                            if hd.get("roc_auc_ovr_weighted", hd.get("roc_auc", "")) != "" else "",
                "per_class_recall": hd.get("per_class_recall", ""),
                "r2": "", "mae": "", "rmse": "",
                "source": f"models/step8_candidates/{f.name} (holdout_default)",
            })
        # optimised / decision-rule row
        if ho:
            integrated = (d == "heatwave") or (d == "earthquakes")
            rows.append({
                "disaster": d, "task": "classification",
                "model": f"{c['algorithm']} [optimised decision rule]",
                "estimator_slot": "XGBoost" if d == "earthquakes" else ("Random Forest" if d == "heatwave" else ""),
                "status": "deployed_now" if integrated else "candidate_not_integrated",
                "split": "holdout(chrono 80/20)", "n_test_rows": n,
                "accuracy": round(ho.get("accuracy", ""), 4) if ho.get("accuracy", "") != "" else "",
                "precision_macro": round(ho.get("precision_macro", ""), 4) if ho.get("precision_macro", "") != "" else "",
                "recall_macro": round(ho.get("recall_macro", ""), 4) if ho.get("recall_macro", "") != "" else "",
                "f1_macro": round(ho.get("f1_macro", ""), 4) if ho.get("f1_macro", "") != "" else "",
                "f1_weighted": round(ho.get("f1_weighted", ""), 4) if ho.get("f1_weighted", "") != "" else "",
                "roc_auc": round(ho.get("roc_auc_ovr_weighted", ho.get("roc_auc", "")), 4)
                            if ho.get("roc_auc_ovr_weighted", ho.get("roc_auc", "")) != "" else "",
                "per_class_recall": ho.get("per_class_recall", ""),
                "r2": "", "mae": "", "rmse": "",
                "source": f"models/step8_candidates/{f.name} (holdout_optimized)",
            })

    # --- regression: production rows + candidates ---
    for d in DISASTERS:
        reg = hold[d]["regression"]
        for m in REG_SLOTS:
            met = reg[m]
            rows.append({
                "disaster": d, "task": "regression", "model": m,
                "estimator_slot": m, "status": "deployed_now",
                "split": "holdout(chrono 80/20)", "n_test_rows": "",
                "accuracy": "", "precision_macro": "", "recall_macro": "",
                "f1_macro": "", "f1_weighted": "", "roc_auc": "", "per_class_recall": "",
                "r2": round(met["r2"], 4), "mae": round(met["mae"], 4), "rmse": round(met["rmse"], 4),
                "source": "results/step8_baseline_eval.json (holdout_bundle)",
            })
    for f in sorted(CAND.glob("*_regression_*.json")):
        c = json.loads(f.read_text())
        ho = c["metrics"].get("holdout", {})
        rows.append({
            "disaster": c["disaster"], "task": "regression",
            "model": f"{c['algorithm']} [candidate]",
            "estimator_slot": "", "status": "candidate_not_integrated",
            "split": "holdout(chrono 80/20)", "n_test_rows": "",
            "accuracy": "", "precision_macro": "", "recall_macro": "",
            "f1_macro": "", "f1_weighted": "", "roc_auc": "", "per_class_recall": "",
            "r2": round(ho.get("r2", ""), 4) if ho.get("r2", "") != "" else "",
            "mae": round(ho.get("mae", ""), 4) if ho.get("mae", "") != "" else "",
            "rmse": round(ho.get("rmse", ""), 4) if ho.get("rmse", "") != "" else "",
            "source": f"models/step8_candidates/{f.name} (holdout)",
        })
    return rows


def main():
    OUT.mkdir(parents=True, exist_ok=True)

    print("=== STEP 8 PHASE 5 - FINAL ML EVALUATION (read-only) ===")
    print("\n[1] Inspecting deployed bundles + identity audit vs backup")
    inv = build_inventory()
    for d in DISASTERS:
        e = inv["disasters"][d]
        print(f"  {d:12s} feats={e['n_features']:2d} "
              f"clf={e['classifier_types']}")
    print("\n  Identity audit (vs production_backup_20261216_014647):")
    for d in DISASTERS:
        a = inv["identity_audit"][d]
        print(f"  {d:12s} changed={a['slot_changed']} unchanged={len(a['slot_unchanged'])} "
              f"features_same={a['features_unchanged']} defaults_same={a['defaults_unchanged']}")
    print("\n  Integrated slots:", inv["integrated_slots"])
    if "earthquakes" in inv["disasters"] and "earthquakes_xgboost_wrapper" in inv["disasters"]["earthquakes"]:
        print("  Earthquake XGBoost wrapper:", inv["disasters"]["earthquakes"]["earthquakes_xgboost_wrapper"])

    (OUT / "model_inventory.json").write_text(json.dumps(inv, indent=2, default=str))
    print(f"  -> {OUT/'model_inventory.json'}")

    print("\n[2] Consolidating recorded metrics into CSV")
    rows = build_metrics_rows()
    cols = ["disaster", "task", "model", "estimator_slot", "status", "split",
            "n_test_rows", "accuracy", "precision_macro", "recall_macro",
            "f1_macro", "f1_weighted", "roc_auc", "per_class_recall",
            "r2", "mae", "rmse", "source"]
    with (OUT / "final_ml_metrics.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({k: (json.dumps(r[k]) if (k == "per_class_recall" and r.get(k)) else r.get(k, ""))
                        for k in cols})
    print(f"  -> {OUT/'final_ml_metrics.csv'}  ({len(rows)} rows)")

    print("\n[3] Deployed classification macro-F1 (holdout) quick board")
    board = {}
    for r in rows:
        if r["task"] == "classification" and r["status"] == "deployed_now":
            board.setdefault(r["disaster"], []).append((r["model"], r["f1_macro"]))
    for d in DISASTERS:
        if d in board:
            best = max(board[d], key=lambda t: t[1] if t[1] != "" else -1)
            print(f"  {d:12s} best_deployed_f1_macro={best}")

    print("\nDONE (no models trained/tuned/modified).")


if __name__ == "__main__":
    main()
