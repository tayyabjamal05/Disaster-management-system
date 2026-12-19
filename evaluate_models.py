"""
DISASTER AI - STEP 8 PHASE 2: Reproducible model evaluation
==========================================================
Non-destructive evaluation of the 5 production model bundles (40 models).

Methodology
-----------
For every disaster category we report two complementary measurements that use
methods identical to the production pipeline (train_models.py / save_models.py):

  A. HOLDOUT  - the saved bundle models are scored on the SAME chronological
                80/20 split used to create the results/*.csv baseline. This
                verifies that the deployed artifacts reproduce the documented
                baseline (sanity / drift check).

  B. CV       - fresh models (same model family + hyper-parameters as
                production) are evaluated with `TimeSeriesSplit` (expanding
                window, no shuffling) to obtain a variance estimate. Fold count
                is 5 for the small/medium datasets and 3 for the two large ones
                (drought, flood) to keep runtime bounded.

Metrics
-------
Classification : accuracy, weighted + macro precision/recall/F1, confusion
                 matrix, per-class recall, ROC-AUC (OvR weighted; binary AUC for
                 the 2-class heatwave task).
Regression     : MAE, MSE, RMSE, R^2.

Nothing is overwritten: results are written to results/step8_baseline_eval.json.

Run:  python evaluate_models.py
"""

import json
import time
import warnings
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    r2_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import TimeSeriesSplit

from train_models import DATASETS, get_classifiers, get_regressors

warnings.filterwarnings("ignore")

OUT = Path("results") / "step8_baseline_eval.json"
CV_FOLDS = {"earthquakes": 5, "landslide": 5, "heatwave": 4, "drought": 3, "flood": 3}


def load_category(name):
    csv_path, cls_col, reg_col = DATASETS[name]
    df = pd.read_csv(csv_path)
    feature_cols = [c for c in df.columns if c not in {cls_col, reg_col}]
    X = df[feature_cols].apply(pd.to_numeric, errors="coerce").fillna(0.0)
    y_cls = df[cls_col].astype(int).values
    y_reg = pd.to_numeric(df[reg_col], errors="coerce").fillna(0.0).values
    return X, y_cls, y_reg, feature_cols


def clf_metrics(y, pred, proba):
    m = {
        "accuracy": float(accuracy_score(y, pred)),
        "precision_weighted": float(precision_score(y, pred, average="weighted", zero_division=0)),
        "recall_weighted": float(recall_score(y, pred, average="weighted", zero_division=0)),
        "f1_weighted": float(f1_score(y, pred, average="weighted", zero_division=0)),
        "precision_macro": float(precision_score(y, pred, average="macro", zero_division=0)),
        "recall_macro": float(recall_score(y, pred, average="macro", zero_division=0)),
        "f1_macro": float(f1_score(y, pred, average="macro", zero_division=0)),
    }
    cm = confusion_matrix(y, pred)
    m["confusion_matrix"] = cm.tolist()
    with np.errstate(divide="ignore", invalid="ignore"):
        per_class_recall = np.where(cm.sum(axis=1) > 0, np.diag(cm) / cm.sum(axis=1), 0.0)
    m["per_class_recall"] = [round(float(v), 4) for v in per_class_recall]
    try:
        classes = np.unique(y)
        if proba is not None:
            if len(classes) > 2:
                m["roc_auc_ovr_weighted"] = float(
                    roc_auc_score(y, proba, multi_class="ovr", average="weighted")
                )
            else:
                m["roc_auc"] = float(roc_auc_score(y, proba[:, 1]))
    except Exception as exc:  # pragma: no cover - defensive
        m["roc_auc_note"] = str(exc)
    return m


def reg_metrics(y, pred):
    rmse = float(np.sqrt(mean_squared_error(y, pred)))
    return {
        "mae": float(mean_absolute_error(y, pred)),
        "mse": float(mean_squared_error(y, pred)),
        "rmse": rmse,
        "r2": float(r2_score(y, pred)),
    }


def mean_std(values):
    arr = np.array(values, dtype=float)
    return {"mean": round(float(arr.mean()), 4), "std": round(float(arr.std()), 4), "n": len(arr)}


def main():
    report = {"methodology": {}, "holdout_bundle": {}, "cross_validation": {}}
    report["methodology"] = {
        "holdout": "saved bundle models scored on chronological 80/20 split (iloc[:int(n*0.8)])",
        "cv": "TimeSeriesSplit expanding window, no shuffle; fresh models with production hyper-parameters",
        "cv_folds": CV_FOLDS,
        "classification_metrics": ["accuracy", "precision/recall/f1 (weighted+macro)", "confusion_matrix",
                                    "per_class_recall", "roc_auc"],
        "regression_metrics": ["mae", "mse", "rmse", "r2"],
    }

    for name in DATASETS:
        t0 = time.time()
        X, y_cls, y_reg, feature_cols = load_category(name)
        Xv = X.values
        n = len(X)
        split_idx = int(n * 0.8)
        n_classes = int(len(np.unique(y_cls)))
        print(f"\n===== {name.upper()} (rows={n:,}, features={len(feature_cols)}, classes={n_classes}) =====")

        # ---- A. HOLDOUT: score the saved bundle ---------------------------------
        bundle = joblib.load(Path("models") / f"{name}_bundle.joblib")
        Xtr, Xte = Xv[:split_idx], Xv[split_idx:]
        ytr_c, yte_c = y_cls[:split_idx], y_cls[split_idx:]
        ytr_r, yte_r = y_reg[:split_idx], y_reg[split_idx:]

        hold = {"classification": {}, "regression": {}}
        for mname, model in bundle["classifiers"].items():
            pred = model.predict(Xte)
            try:
                proba = model.predict_proba(Xte)
            except Exception:
                proba = None
            hold["classification"][mname] = clf_metrics(yte_c, pred, proba)
            print(f"  [HOLDOUT-CLF] {mname:22s} acc={hold['classification'][mname]['accuracy']:.4f} "
                  f"f1w={hold['classification'][mname]['f1_weighted']:.4f}")
        for mname, model in bundle["regressors"].items():
            pred = model.predict(Xte)
            hold["regression"][mname] = reg_metrics(yte_r, pred)
            print(f"  [HOLDOUT-REG] {mname:24s} r2={hold['regression'][mname]['r2']:.4f} "
                  f"mae={hold['regression'][mname]['mae']:.4f}")
        report["holdout_bundle"][name] = hold

        # ---- B. CROSS-VALIDATION: fresh production-config models ---------------
        folds = CV_FOLDS[name]
        tscv = TimeSeriesSplit(n_splits=folds)
        cv_clf = {m: {} for m in get_classifiers(n_classes=n_classes)}
        cv_reg = {m: {} for m in get_regressors()}
        clf_collect = {m: {k: [] for k in ["accuracy", "f1_weighted", "f1_macro", "recall_macro",
                                           "roc_auc_ovr_weighted", "roc_auc"]} for m in cv_clf}
        reg_collect = {m: {k: [] for k in ["mae", "mse", "rmse", "r2"]} for m in cv_reg}

        for fold, (tr, te) in enumerate(tscv.split(Xv), 1):
            print(f"  -- CV fold {fold}/{folds} (train={len(tr):,}, test={len(te):,})")
            for mname, model in get_classifiers(n_classes=n_classes).items():
                model.fit(Xv[tr], y_cls[tr])
                pred = model.predict(Xv[te])
                try:
                    proba = model.predict_proba(Xv[te])
                except Exception:
                    proba = None
                mm = clf_metrics(y_cls[te], pred, proba)
                for k in clf_collect[mname]:
                    if k in mm:
                        clf_collect[mname][k].append(mm[k])
            for mname, model in get_regressors().items():
                model.fit(Xv[tr], y_reg[tr])
                pred = model.predict(Xv[te])
                mm = reg_metrics(y_reg[te], pred)
                for k in reg_collect[mname]:
                    reg_collect[mname][k].append(mm[k])

        cv_clf = {m: {k: mean_std(v) for k, v in vals.items() if v} for m, vals in clf_collect.items()}
        cv_reg = {m: {k: mean_std(v) for k, v in vals.items() if v} for m, vals in reg_collect.items()}
        report["cross_validation"][name] = {"classification": cv_clf, "regression": cv_reg}
        print(f"  CV done in {time.time()-t0:.1f}s")

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2))
    print(f"\nSaved evaluation -> {OUT}")


if __name__ == "__main__":
    main()
