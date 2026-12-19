"""
DISASTER AI - STEP 8 PHASE 3: Scientific model improvement experiments
=====================================================================

Goal
----
Investigate and (where scientifically justified) improve the classifier /
regressor quality per disaster category, with emphasis on minority-class
recall and macro F1 rather than headline accuracy.

Scientific protocol (identical for every candidate and every category)
---------------------------------------------------------------------
  * The FINAL chronological holdout (last 20% of rows) is LOCKED. It is scored
    exactly once, only after a candidate has been fully selected.
  * All feature engineering, hyper-parameter choice and decision-threshold /
    class-weight selection happen INSIDE the training portion (first 80%),
    using chronological ``TimeSeriesSplit`` (expanding window, no shuffle).
  * No future observation is ever used to predict a past observation.
  * Class weighting / cost-sensitive learning, PR-curve analysis and
    threshold optimisation use only out-of-fold predictions from the training
    portion.
  * Nothing in ``models/`` (production bundles) or ``processed_data/`` is
    modified. Candidates go to ``models/step8_candidates/``.

Outputs
-------
  results/step8_phase3/<category>.json          per-category experiment log
  results/step8_phase3/plots/<category>_pr.png  precision-recall curves
  models/step8_candidates/<category>_<cand>.joblib + .json

Run:  python step8_phase3_experiments.py [category ...]
      (no args -> all categories)
"""

import json
import sys
import time
import warnings
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.feature_selection import SelectKBest, f_classif
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_recall_curve,
    precision_score,
    r2_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier, XGBRegressor

from train_models import DATASETS

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

warnings.filterwarnings("ignore")

RANDOM_STATE = 42
HOLDOUT_FRAC = 0.8
CV_FOLDS = {"earthquakes": 5, "landslide": 5, "heatwave": 3, "drought": 3, "flood": 3}
MINORITY_CLASS = {"earthquakes": 2, "landslide": 2, "heatwave": 1, "drought": 3, "flood": 1}

OUT_DIR = Path("results") / "step8_phase3"
PLOT_DIR = OUT_DIR / "plots"
CAND_DIR = Path("models") / "step8_candidates"
BASELINE_JSON = Path("results") / "step8_baseline_eval.json"


# --------------------------------------------------------------------------- #
# Data loading / metrics
# --------------------------------------------------------------------------- #
def load_category(name):
    csv_path, cls_col, reg_col = DATASETS[name]
    df = pd.read_csv(csv_path)
    feature_cols = [c for c in df.columns if c not in {cls_col, reg_col}]
    X = df[feature_cols].apply(pd.to_numeric, errors="coerce").fillna(0.0).values.astype(float)
    y_cls = df[cls_col].astype(int).values
    y_reg = pd.to_numeric(df[reg_col], errors="coerce").fillna(0.0).values.astype(float)
    return df, X, y_cls, y_reg, feature_cols


def clf_metrics(y, pred, proba, n_classes):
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
        per_class_precision = np.where(cm.sum(axis=0) > 0, np.diag(cm) / cm.sum(axis=0), 0.0)
    m["per_class_recall"] = [round(float(v), 4) for v in per_class_recall]
    m["per_class_precision"] = [round(float(v), 4) for v in per_class_precision]
    if proba is not None:
        try:
            classes = np.unique(y)
            if len(classes) > 2:
                m["roc_auc_ovr_weighted"] = float(
                    roc_auc_score(y, proba, multi_class="ovr", average="weighted")
                )
                if set(np.unique(y).tolist()) == set(range(n_classes)):
                    m["pr_auc_macro"] = float(average_precision_score(np.eye(n_classes)[y], proba,
                                                                      average="macro"))
            else:
                m["roc_auc"] = float(roc_auc_score(y, proba[:, 1]))
                m["pr_auc_pos"] = float(average_precision_score(y, proba[:, 1]))
        except Exception as exc:  # pragma: no cover - defensive
            m["auc_note"] = str(exc)
    return m


def reg_metrics(y, pred):
    return {
        "mae": float(mean_absolute_error(y, pred)),
        "mse": float(mean_squared_error(y, pred)),
        "rmse": float(np.sqrt(mean_squared_error(y, pred))),
        "r2": float(r2_score(y, pred)),
    }


def _agg(fold_metrics):
    keys = [k for k in fold_metrics[0] if k not in
            {"confusion_matrix", "per_class_recall", "per_class_precision"}]
    out = {k: {"mean": round(float(np.mean([f[k] for f in fold_metrics])), 4),
               "std": round(float(np.std([f[k] for f in fold_metrics])), 4),
               "n": len(fold_metrics)}
           for k in keys if all(isinstance(f.get(k), (int, float)) for f in fold_metrics)}
    if "per_class_recall" in fold_metrics[0]:
        pr = np.mean([f["per_class_recall"] for f in fold_metrics], axis=0)
        pp = np.mean([f["per_class_precision"] for f in fold_metrics], axis=0)
        out["per_class_recall_mean"] = [round(float(v), 4) for v in pr]
        out["per_class_precision_mean"] = [round(float(v), 4) for v in pp]
    return out


# --------------------------------------------------------------------------- #
# Class weighting helpers
# --------------------------------------------------------------------------- #
def balanced_weights(y, power=1.0):
    classes, counts = np.unique(y, return_counts=True)
    w = (len(y) / (len(classes) * counts.astype(float))) ** power
    lookup = dict(zip(classes, w))
    return np.array([lookup[c] for c in y])


def fit_model(model, X, y, sample_weight=None):
    if sample_weight is None:
        model.fit(X, y)
    elif isinstance(model, Pipeline):
        step = model.steps[-1][0]
        model.fit(X, y, **{f"{step}__sample_weight": sample_weight})
    else:
        model.fit(X, y, sample_weight=sample_weight)
    return model


# --------------------------------------------------------------------------- #
# Threshold / class-weight optimisation (uses OOF only)
# --------------------------------------------------------------------------- #
def decide(P, class_weights):
    return (P * np.asarray(class_weights)).argmax(axis=1)


def optimize_class_weights(P, y, n_classes, max_iter=4):
    """Coordinate ascent on per-class multipliers to maximise macro F1."""
    grid = [0.25, 0.4, 0.6, 0.8, 1.0, 1.3, 1.6, 2.0, 2.5, 3.0, 4.0]
    w = np.ones(n_classes)
    best = f1_score(y, decide(P, w), average="macro", zero_division=0)
    for _ in range(max_iter):
        improved = False
        for c in range(n_classes):
            for g in grid:
                w2 = w.copy()
                w2[c] = g
                s = f1_score(y, decide(P, w2), average="macro", zero_division=0)
                if s > best + 1e-6:
                    best, w, improved = s, w2, True
        if not improved:
            break
    return w, float(best)


def binary_threshold_table(p_pos, y, thresholds=None):
    if thresholds is None:
        thresholds = np.round(np.arange(0.05, 1.0, 0.05), 2)
    rows = []
    for t in thresholds:
        pred = (p_pos >= t).astype(int)
        rows.append({
            "threshold": float(round(t, 2)),
            "precision_pos": round(float(precision_score(y, pred, zero_division=0)), 4),
            "recall_pos": round(float(recall_score(y, pred, zero_division=0)), 4),
            "f1_pos": round(float(f1_score(y, pred, zero_division=0)), 4),
        })
    return rows


# --------------------------------------------------------------------------- #
# Candidate model builders
# --------------------------------------------------------------------------- #
def xgb_clf(n_classes, **over):
    kw = dict(n_estimators=250, max_depth=7, learning_rate=0.07, subsample=0.85,
              colsample_bytree=0.85, min_child_weight=3, reg_alpha=0.1, reg_lambda=1.0,
              random_state=RANDOM_STATE, n_jobs=-1,
              eval_metric="mlogloss" if n_classes > 2 else "logloss")
    kw.update(over)
    return XGBClassifier(**kw)


def prod_rf_clf():
    return RandomForestClassifier(n_estimators=200, max_depth=20, min_samples_leaf=3,
                                  n_jobs=-1, random_state=RANDOM_STATE)


def prod_lr_clf(balanced=False):
    return make_pipeline(
        StandardScaler(),
        LogisticRegression(C=2.0, max_iter=2000, class_weight="balanced" if balanced else None,
                           random_state=RANDOM_STATE),
    )


def xgb_reg(**over):
    kw = dict(n_estimators=250, max_depth=7, learning_rate=0.07, subsample=0.85,
              colsample_bytree=0.85, min_child_weight=3, reg_alpha=0.1, reg_lambda=1.0,
              random_state=RANDOM_STATE, n_jobs=-1)
    kw.update(over)
    return XGBRegressor(**kw)


def spec(model, sw=None, keep=None, note=""):
    return {"model": model, "sw": sw, "keep": keep, "note": note}


def build_classification_candidates(name, n_classes, feature_cols):
    """Return {candidate_name: spec}. keep = index list of features to use."""
    n_feat = len(feature_cols)
    c = {}
    # --- production reference models (identical hyper-params to train_models.py)
    c["baseline_lr"] = spec(prod_lr_clf(False), note="production LogisticRegression reference")
    c["baseline_rf"] = spec(prod_rf_clf(), note="production RandomForest reference")
    c["baseline_xgb"] = spec(xgb_clf(n_classes), note="production XGBoost reference")
    # --- class-weighted / cost-sensitive candidates
    c["balanced_lr"] = spec(prod_lr_clf(True), note="LogisticRegression class_weight=balanced")
    c["balanced_rf"] = spec(
        RandomForestClassifier(n_estimators=200, max_depth=20, min_samples_leaf=3,
                               class_weight="balanced_subsample", n_jobs=-1,
                               random_state=RANDOM_STATE),
        note="RandomForest class_weight=balanced_subsample")
    c["balanced_xgb"] = spec(xgb_clf(n_classes), sw="balanced",
                             note="XGBoost with balanced sample weights")
    # --- feature-selected candidate (selection fitted inside each fold -> leak-free)
    c["balanced_rf_selected"] = spec(
        make_pipeline(
            SelectKBest(f_classif, k=min(20, n_feat)),
            RandomForestClassifier(n_estimators=300, max_depth=18, min_samples_leaf=3,
                                   class_weight="balanced_subsample", n_jobs=-1,
                                   random_state=RANDOM_STATE)),
        note="SelectKBest(f_classif,k=20) + balanced RandomForest")
    c["balanced_xgb_tuned"] = spec(
        xgb_clf(n_classes, n_estimators=400, max_depth=6, learning_rate=0.05,
                subsample=0.9, colsample_bytree=0.8, min_child_weight=1,
                reg_alpha=0.0, reg_lambda=2.0, gamma=0.1),
        sw="balanced", note="tuned XGBoost + balanced sample weights")
    if name == "drought":
        # climate-context only (no SPEI/SPI family) -> collinearity ablation
        keep = [i for i, f in enumerate(feature_cols)
                if not (f.startswith("SPEI") or f.startswith("SPI")
                        or "spei" in f.lower() or "spi" in f.lower())]
        c["balanced_rf_context_only"] = spec(
            RandomForestClassifier(n_estimators=300, max_depth=18, min_samples_leaf=3,
                                   class_weight="balanced_subsample", n_jobs=-1,
                                   random_state=RANDOM_STATE),
            keep=keep, note="ablation: no SPEI/SPI features (context-only baseline)")
    return c


def build_regression_candidates(name, feature_cols):
    r = {
        "linear": spec(make_pipeline(StandardScaler(), LinearRegression()), note="production LinearRegression"),
        "rf": spec(RandomForestRegressor(n_estimators=200, max_depth=20, min_samples_leaf=3,
                                         n_jobs=-1, random_state=RANDOM_STATE),
                   note="production RandomForestRegressor"),
        "xgb": spec(xgb_reg(), note="production XGBoostRegressor"),
    }
    if name == "drought":
        keep = [i for i, f in enumerate(feature_cols)
                if not (f.startswith("SPEI") or f.startswith("SPI")
                        or "spei" in f.lower() or "spi" in f.lower())]
        r["rf_context_only"] = spec(
            RandomForestRegressor(n_estimators=200, max_depth=20, min_samples_leaf=3,
                                  n_jobs=-1, random_state=RANDOM_STATE),
            keep=keep, note="ablation: no SPEI/SPI features -> tests genuine prediction vs measurement reproduction")
    return r


# --------------------------------------------------------------------------- #
# CV runners
# --------------------------------------------------------------------------- #
def run_clf_cv(specd, Xtr, ytr, tscv, n_classes):
    keep = specd["keep"]
    Xk = Xtr[:, keep] if keep is not None else Xtr
    oof_proba = np.full((len(ytr), n_classes), np.nan)
    fold_metrics = []
    for tr, te in tscv.split(Xk):
        model = clone(specd["model"])
        sw = None
        if specd["sw"] in ("balanced", "sqrt_balanced"):
            sw = balanced_weights(ytr[tr], power=1.0 if specd["sw"] == "balanced" else 0.5)
        fit_model(model, Xk[tr], ytr[tr], sw)
        proba = model.predict_proba(Xk[te])
        oof_proba[te] = proba
        pred = model.classes_[proba.argmax(axis=1)]
        fold_metrics.append(clf_metrics(ytr[te], pred, proba, n_classes))
    agg = _agg(fold_metrics)
    mask = ~np.isnan(oof_proba).any(axis=1)
    P, yt = oof_proba[mask], ytr[mask]
    w, f1_opt = optimize_class_weights(P, yt, n_classes)
    opt_pred = decide(P, w)
    opt_metrics = {
        "macro_f1": round(float(f1_score(yt, opt_pred, average="macro", zero_division=0)), 4),
        "weighted_f1": round(float(f1_score(yt, opt_pred, average="weighted", zero_division=0)), 4),
        "per_class_recall": [round(float(v), 4) for v in
                             recall_score(yt, opt_pred, average=None, labels=range(n_classes), zero_division=0)],
        "per_class_precision": [round(float(v), 4) for v in
                                precision_score(yt, opt_pred, average=None, labels=range(n_classes), zero_division=0)],
        "accuracy": round(float(accuracy_score(yt, opt_pred)), 4),
    }
    return agg, P, yt, w.tolist(), opt_metrics


def run_reg_cv(specd, Xtr, ytr, tscv):
    keep = specd["keep"]
    Xk = Xtr[:, keep] if keep is not None else Xtr
    fold_metrics = []
    for tr, te in tscv.split(Xk):
        model = clone(specd["model"])
        sw = None
        if specd["sw"] in ("balanced", "sqrt_balanced"):
            sw = balanced_weights(ytr[tr], power=1.0 if specd["sw"] == "balanced" else 0.5)
        fit_model(model, Xk[tr], ytr[tr], sw)
        pred = model.predict(Xk[te])
        fold_metrics.append(reg_metrics(ytr[te], pred))
    return _agg(fold_metrics)


# --------------------------------------------------------------------------- #
# Plotting
# --------------------------------------------------------------------------- #
def plot_pr_curves(name, P, yt, n_classes, minority_classes):
    plt.figure(figsize=(6, 5))
    for cls in minority_classes:
        yb = (yt == cls).astype(int)
        if yb.sum() == 0:
            continue
        prec, rec, _ = precision_recall_curve(yb, P[:, cls])
        ap = average_precision_score(yb, P[:, cls])
        plt.plot(rec, prec, label=f"class {cls} (AP={ap:.3f})")
    base = max((yt == minority_classes[0]).mean(), 1e-6)
    plt.axhline(base, ls="--", c="grey", lw=1, label=f"prevalence≈{base:.3f}")
    plt.xlabel("Recall")
    plt.ylabel("Precision")
    plt.title(f"{name} — precision/recall (out-of-fold, training only)")
    plt.legend(loc="best", fontsize=8)
    plt.tight_layout()
    PLOT_DIR.mkdir(parents=True, exist_ok=True)
    plt.savefig(PLOT_DIR / f"{name}_pr.png", dpi=110)
    plt.close()


# --------------------------------------------------------------------------- #
# Per-category driver
# --------------------------------------------------------------------------- #
def run_category(name, baseline):
    t0 = time.time()
    df, X, y_cls, y_reg, feature_cols = load_category(name)
    n = len(X)
    split = int(n * HOLDOUT_FRAC)
    Xtr, Xho = X[:split], X[split:]
    ytr_c, yho_c = y_cls[:split], y_cls[split:]
    ytr_r, yho_r = y_reg[:split], y_reg[split:]
    n_classes = int(len(np.unique(y_cls)))
    folds = CV_FOLDS[name]
    tscv = TimeSeriesSplit(n_splits=folds)
    minority = MINORITY_CLASS[name]

    print(f"\n{'='*72}\n{name.upper()}  rows={n:,} feats={len(feature_cols)} classes={n_classes} "
          f"folds={folds} train={split:,} holdout={n-split:,}")

    result = {
        "category": name,
        "n_rows": n,
        "n_features": len(feature_cols),
        "n_classes": n_classes,
        "minority_class": minority,
        "class_distribution": {int(k): int(v) for k, v in zip(*np.unique(y_cls, return_counts=True))},
        "cv_protocol": f"TimeSeriesSplit(n_splits={folds}, expanding window, no shuffle) within first {int(HOLDOUT_FRAC*100)}% only",
        "holdout_protocol": f"locked chronological tail ({n-split:,} rows) scored once",
        "baseline_production_holdout": baseline.get(name, {}),
        "classification": {},
        "regression": {},
    }

    # ---------------- classification ----------------
    clf_cands = build_classification_candidates(name, n_classes, feature_cols)
    clf_meta = {}
    for cname, sd in clf_cands.items():
        print(f"  [CLF-CV] {cname} ...", end="", flush=True)
        agg, P, yt, w, opt = run_clf_cv(sd, Xtr, ytr_c, tscv, n_classes)
        result["classification"][cname] = {
            "algorithm": sd["note"],
            "n_features_used": len(sd["keep"]) if sd["keep"] is not None else len(feature_cols),
            "sample_weight": sd["sw"],
            "cv_default_metrics": agg,
            "optimized_class_weights": w,
            "cv_metrics_at_optimized_weights": opt,
        }
        clf_meta[cname] = (sd, P, yt, w, opt)
        print(f" default f1w={agg['f1_weighted']['mean']:.4f} macro={agg['f1_macro']['mean']:.4f} "
              f"| opt macroF1={opt['macro_f1']:.4f} minRec={opt['per_class_recall'][minority]:.3f} "
              f"({time.time()-t0:.0f}s)")

    # select best by optimised macro F1, tie-break minority recall
    best_clf = max(clf_meta.items(),
                   key=lambda kv: (kv[1][4]["macro_f1"], kv[1][4]["per_class_recall"][minority]))[0]
    sd, P, yt, w, opt = clf_meta[best_clf]
    print(f"  -> best classifier candidate by CV macro-F1: {best_clf} (macroF1={opt['macro_f1']:.4f})")

    # refit best candidate on the FULL training portion, then score the LOCKED holdout once
    keep = sd["keep"]
    Xk_tr = Xtr[:, keep] if keep is not None else Xtr
    Xk_ho = Xho[:, keep] if keep is not None else Xho
    model = clone(sd["model"])
    sw = balanced_weights(ytr_c) if sd["sw"] in ("balanced", "sqrt_balanced") else None
    fit_model(model, Xk_tr, ytr_c, sw)
    proba_ho = model.predict_proba(Xk_ho)
    default_pred = model.classes_[proba_ho.argmax(axis=1)]
    weighted_pred = model.classes_[decide(proba_ho, w)]
    result["classification"][best_clf]["holdout_default"] = clf_metrics(yho_c, default_pred, proba_ho, n_classes)
    result["classification"][best_clf]["holdout_optimized"] = clf_metrics(yho_c, weighted_pred, proba_ho, n_classes)
    result["recommended_classification"] = best_clf

    # threshold analysis (binary -> sweep; multiclass -> class-weight vector already reported)
    if n_classes == 2:
        result["threshold_analysis"] = {
            "candidate": best_clf,
            "curve_source": "out-of-fold training probabilities (holdout untouched)",
            "table": binary_threshold_table(P[:, 1], yt),
        }
        # pick F1-optimal threshold on OOF and re-score holdout at it
        tbl = result["threshold_analysis"]["table"]
        best_t = max(tbl, key=lambda r: r["f1_pos"])["threshold"]
        result["threshold_analysis"]["f1_optimal_threshold_oof"] = best_t
        ho_pred_t = (proba_ho[:, 1] >= best_t).astype(int)
        result["threshold_analysis"]["holdout_at_f1_optimal_threshold"] = clf_metrics(
            yho_c, ho_pred_t, proba_ho, n_classes)
    plot_classes = [1] if n_classes == 2 else [1, 2] + ([3] if n_classes > 3 else [])
    plot_pr_curves(name, P, yt, n_classes, plot_classes)

    # ---------------- regression ----------------
    reg_cands = build_regression_candidates(name, feature_cols)
    for rname, sd_r in reg_cands.items():
        print(f"  [REG-CV] {rname} ...", end="", flush=True)
        agg = run_reg_cv(sd_r, Xtr, ytr_r, tscv)
        result["regression"][rname] = {
            "algorithm": sd_r["note"],
            "n_features_used": len(sd_r["keep"]) if sd_r["keep"] is not None else len(feature_cols),
            "cv_metrics": agg,
        }
        print(f" r2={agg['r2']['mean']:.4f} mae={agg['mae']['mean']:.4f} ({time.time()-t0:.0f}s)")

    best_reg = max(result["regression"].items(), key=lambda kv: kv[1]["cv_metrics"]["r2"]["mean"])[0]
    sd_r = reg_cands[best_reg]
    keep_r = sd_r["keep"]
    Xk_tr = Xtr[:, keep_r] if keep_r is not None else Xtr
    Xk_ho = Xho[:, keep_r] if keep_r is not None else Xho
    model_r = clone(sd_r["model"])
    model_r.fit(Xk_tr, ytr_r)
    result["regression"][best_reg]["holdout"] = reg_metrics(yho_r, model_r.predict(Xk_ho))
    result["recommended_regression"] = best_reg
    print(f"  -> best regressor by CV R2: {best_reg} (holdout r2={result['regression'][best_reg]['holdout']['r2']:.4f})")

    # extra diagnostic: correlations relevant to the category's scientific issue
    num = df.select_dtypes(include="number")
    if name == "drought":
        corr = num.corr()["target_reg_spei3"].drop("target_reg_spei3")
        result["diagnostics"] = {
            "top_corr_with_spei3": {k: round(float(v), 4) for k, v in
                                    corr.reindex(corr.abs().sort_values(ascending=False).index).head(10).items()}
        }
    if name == "landslide":
        corr = num.corr()["target_reg_log_dist"].drop("target_reg_log_dist")
        result["diagnostics"] = {
            "top_abs_corr_with_log_dist": {k: round(float(v), 4) for k, v in
                                           corr.reindex(corr.abs().sort_values(ascending=False).index).head(10).items()},
            "label_definition": "landslide_size: small->0, medium->1, large/very_large->2",
            "regression_target_definition": "log1p(gazetteer_distance) - geocoding match distance, not a physical hazard quantity",
        }

    result["best_classifier_by_cv"] = best_clf
    result["best_regressor_by_cv"] = best_reg

    # ---------------- save candidates ----------------
    CAND_DIR.mkdir(parents=True, exist_ok=True)
    _save_candidate(name, "classification", best_clf, sd, model, feature_cols, Xtr, w,
                    result["classification"][best_clf], minority)
    # regression candidate
    sd_r = reg_cands[best_reg]
    keep_r = sd_r["keep"]
    Xk_tr = Xtr[:, keep_r] if keep_r is not None else Xtr
    reg_model = clone(sd_r["model"])
    reg_model.fit(Xk_tr, ytr_r)
    _save_candidate(name, "regression", best_reg, sd_r, reg_model, feature_cols, Xtr, None,
                    result["regression"][best_reg], None)

    result["runtime_seconds"] = round(time.time() - t0, 1)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / f"{name}.json").write_text(json.dumps(result, indent=2))
    print(f"  saved results/step8_phase3/{name}.json  ({time.time()-t0:.0f}s)")
    return result


def _save_candidate(name, task, cand_name, sd, model, feature_cols, Xtr, weights, metrics, minority):
    """Persist one candidate bundle + sidecar metadata (production bundles untouched)."""
    keep = sd["keep"]
    feats = [feature_cols[i] for i in keep] if keep is not None else list(feature_cols)
    Xs = Xtr[:, keep] if keep is not None else Xtr
    defaults = {f: round(float(np.median(Xs[:, i])), 4) for i, f in enumerate(feats)}
    bundle = {
        "disaster": name,
        "task": task,
        "candidate": cand_name,
        "algorithm": sd["note"],
        "features": feats,
        "defaults": defaults,
        "model": model,
        "sample_weight_protocol": sd["sw"],
        "class_weight_vector": weights,
    }
    fname = f"{name}_{task}_{cand_name}"
    joblib.dump(bundle, CAND_DIR / f"{fname}.joblib")
    meta = {
        "candidate_file": f"{fname}.joblib",
        "disaster": name,
        "task": task,
        "algorithm": sd["note"],
        "features_used": feats,
        "n_features": len(feats),
        "sample_weight_protocol": sd["sw"],
        "class_weight_vector": weights,
        "training_methodology": "fit on first 80% chronological rows; selection via TimeSeriesSplit CV inside that window",
        "metrics": metrics,
    }
    (CAND_DIR / f"{fname}.json").write_text(json.dumps(meta, indent=2, default=str))


def main():
    cats = sys.argv[1:] or list(DATASETS.keys())
    baseline = json.loads(BASELINE_JSON.read_text())["holdout_bundle"] if BASELINE_JSON.exists() else {}
    summary = {}
    for name in cats:
        summary[name] = run_category(name, baseline)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    agg_path = OUT_DIR / "summary.json"
    # merge with any previously written per-category summaries
    existing = json.loads(agg_path.read_text()) if agg_path.exists() else {}
    existing.update({k: {"recommended_classification": v.get("recommended_classification"),
                         "recommended_regression": v.get("recommended_regression"),
                         "runtime_seconds": v.get("runtime_seconds")} for k, v in summary.items()})
    agg_path.write_text(json.dumps(existing, indent=2))
    print(f"\nAll done. Summary -> {agg_path}")


if __name__ == "__main__":
    main()
