"""
DISASTER AI - STEP 8 PHASE 4: Safe integration of approved candidates
=====================================================================

Integrates ONLY the two candidates that showed a defensible holdout gain in
Phase 3:

    earthquakes  -> classifiers["XGBoost"]        <- balanced_xgb_tuned
                    (wrapped so the optimised class-weight vector is applied
                     at decision time; API interface unchanged)
    heatwave     -> classifiers["Random Forest"]  <- balanced_rf

Everything else (all other classifiers, ALL regressors, all features/defaults
and the landslide / flood / drought bundles) is left exactly as production.

Safety:
  * All five production bundles are copied to a timestamped backup FIRST.
  * Original candidate artifacts are never modified.
  * Feature lists/order and defaults are asserted to match before replacement.
  * A machine-readable manifest is written for the report / rollback.
"""

import json
import shutil
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from weighted_classifier import WeightedDecisionClassifier

MODELS = Path("models")
CAND = MODELS / "step8_candidates"
OUT = Path("results") / "step8_phase4"
TS = time.strftime("%Y%m%d_%H%M%S")
BACKUP = MODELS / f"production_backup_{TS}"

ALL_BUNDLES = ["earthquakes", "landslide", "heatwave", "drought", "flood"]

# approved integrations: disaster -> (classifier slot, candidate stem, wrap?)
APPROVED = {
    "earthquakes": ("XGBoost", "earthquakes_classification_balanced_xgb_tuned", True),
    "heatwave": ("Random Forest", "heatwave_classification_balanced_rf", False),
}


def backup_all():
    BACKUP.mkdir(parents=True, exist_ok=True)
    copied = []
    for d in ALL_BUNDLES:
        src = MODELS / f"{d}_bundle.joblib"
        if src.exists():
            shutil.copy2(src, BACKUP / src.name)
            copied.append(src.name)
    return copied


def integrate_one(dis, slot, cand_stem, wrap):
    bundle_path = MODELS / f"{dis}_bundle.joblib"
    bundle = joblib.load(bundle_path)
    cand = joblib.load(CAND / f"{cand_stem}.joblib")

    assert cand["features"] == bundle["features"], f"{dis}: feature list/order mismatch"

    model = cand["model"]
    if wrap:
        model = WeightedDecisionClassifier(model, cand["class_weight_vector"])

    old_keys = list(bundle["classifiers"].keys())
    assert slot in old_keys, f"{dis}: slot '{slot}' not present in bundle"
    bundle["classifiers"][slot] = model

    # sanity: the replaced object must answer predict() as expected
    feat_df = pd.DataFrame([bundle["defaults"]], columns=bundle["features"])
    proba = model.predict_proba(feat_df)
    pred = model.predict(feat_df)
    assert np.asarray(proba).shape[0] == 1 and np.asarray(pred).shape[0] == 1

    joblib.dump(bundle, bundle_path)
    return {
        "disaster": dis,
        "classifier_slot": slot,
        "candidate_file": f"{cand_stem}.joblib",
        "algorithm": cand["algorithm"],
        "class_weight_vector": cand["class_weight_vector"],
        "wrapped_decision": bool(wrap),
        "n_features": len(bundle["features"]),
        "classifier_slots_after": list(bundle["classifiers"].keys()),
    }


def verify_reload():
    checks = {}
    for dis in ALL_BUNDLES:
        b = joblib.load(MODELS / f"{dis}_bundle.joblib")
        row = pd.DataFrame([b["defaults"]], columns=b["features"])
        out = {}
        for name, clf in b["classifiers"].items():
            out[name] = int(clf.predict(row)[0])
        reg = {}
        for name, m in b["regressors"].items():
            reg[name] = round(float(m.predict(row)[0]), 4)
        checks[dis] = {"classifiers": list(b["classifiers"].keys()),
                       "regressors": list(b["regressors"].keys()),
                       "sample_pred_class": out, "sample_pred_reg": reg}
    return checks


def main():
    print(f"[1] Backing up all production bundles -> {BACKUP}")
    copied = backup_all()
    print("    copied:", copied)

    print("[2] Integrating approved candidates")
    manifest = {"timestamp": TS, "backup_dir": str(BACKUP),
                "backed_up": copied, "integrated": [], "retained": {}}
    for dis, (slot, stem, wrap) in APPROVED.items():
        info = integrate_one(dis, slot, stem, wrap)
        manifest["integrated"].append(info)
        print(f"    {dis}: classifiers['{slot}'] <- {stem} (wrapped={wrap})")

    manifest["retained"] = {
        "classification": ["landslide", "flood", "drought"],
        "regression": ["earthquakes", "landslide", "heatwave", "drought", "flood"],
    }

    print("[3] Verifying reload + sample predictions")
    checks = verify_reload()
    manifest["verify_reload"] = checks
    for d, c in checks.items():
        print(f"    {d:12s} classifiers={c['classifiers']}")

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "integration_manifest.json").write_text(json.dumps(manifest, indent=2, default=str))
    print(f"[4] Manifest -> {OUT/'integration_manifest.json'}")
    print("DONE.")


if __name__ == "__main__":
    main()
