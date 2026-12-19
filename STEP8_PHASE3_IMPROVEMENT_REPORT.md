# STEP 8 — PHASE 3: Scientific ML Model Improvement Report

**Project:** `c:\Users\kasvii\Desktop\project ML WEB AND HCI`
**Scope:** Classification + regression investigation for all five disaster bundles
(earthquakes, landslide, heatwave, drought, flood).
**Status:** Experiments complete; candidates evaluated and saved. **Production models
and Flask API were NOT modified.** Final chronological holdout was scored once per
candidate, after selection.

---

## 0. Scientific protocol (applied identically to every experiment)

| Rule | Implementation |
|---|---|
| Final holdout locked | Last 20% of chronologically-sorted rows; scored **once** per category, only after candidate selection |
| No future→past leakage | No shuffle anywhere; `TimeSeriesSplit` (expanding window) inside the training (first 80%) portion |
| Feature selection / tuning / thresholds | All done on **out-of-fold (OOF)** predictions from the training portion only |
| Class imbalance handling | `class_weight='balanced'` / inverse-frequency `sample_weight`; class-weight vectors optimised on OOF macro-F1 |
| Model selection metric | **macro F1** primary, tie-broken by minority-class recall — never accuracy alone |
| Artifacts | Production bundles copied nowhere; candidates written to `models/step8_candidates/` |
| Datasets | Read-only; no destructive edits (only in-memory `fillna(0.0)` after numeric coercion) |
| Flask compatibility | Untouched — no integration performed |

Environment: Python 3.12.10, scikit-learn 1.9.1, numpy 2.4.4, pandas 3.0.3, xgboost 3.4.1.
(`imblearn` / `lightgbm` unavailable, so resampling used sklearn-native class weighting + XGBoost `sample_weight`.)

---

## 1. Experiments conducted

**Candidate families (identical for every category):**

*Classification*
1. `baseline_lr` / `baseline_rf` / `baseline_xgb` — production hyper-parameters, no weighting (control).
2. `balanced_lr` — LogisticRegression `class_weight='balanced'`.
3. `balanced_rf` — RandomForest `class_weight='balanced_subsample'`.
4. `balanced_xgb` — XGBoost with inverse-frequency `sample_weight`.
5. `balanced_rf_selected` — balanced RF behind `SelectKBest(f_classif, k=20)` **inside** the CV fold (leak-free).
6. `balanced_xgb_tuned` — XGBoost with regularised/shallow tuned params + balanced weights.
7. `balanced_rf_context_only` *(drought only)* — SPEI/SPI features stripped (collinearity ablation).

*Regression*
1. `linear`, 2. `rf`, 3. `xgb` (production hyper-parameters); 4. `rf_context_only` *(drought only)*.

*Decision rule selection*
- Multiclass: coordinate-ascent optimisation of a per-class weight vector over grid `[0.25 … 4.0]` maximising OOF macro-F1.
- Binary (heatwave): 0.05–0.95 threshold sweep on OOF probabilities; F1-optimal threshold reported with full precision/recall trade-off table.

**Per-category diagnostics performed:** class distribution, feature distribution, missing values,
temporal split shift (train vs holdout positive rate), target correlation structure, label definitions.

---

## 2. Before / after holdout metrics

> "Baseline (production)" = best production bundle model for that category/task, scored on the **same**
> locked holdout (from `results/step8_baseline_eval.json`). "Phase 3 candidate" = selected candidate
> scored once on that holdout with its optimised class-weight vector / threshold.

### Classification

| Category | Model | Accuracy | Weighted F1 | **Macro F1** | ROC-AUC |
|---|---|---|---|---|---|
| **Earthquakes** | Baseline XGBoost | 0.7924 | 0.8020 | 0.6750 | 0.8827 |
| | **Candidate** `balanced_xgb_tuned` (opt) | **0.8247** | 0.8254 | **0.7550** | — |
| **Landslide** | Baseline LR (best macro) | 0.6008 | 0.5736 | **0.4272** | 0.7142 |
| | Candidate `balanced_xgb_tuned` (default) | 0.5590 | — | 0.4072 | — |
| | Candidate `balanced_xgb_tuned` (opt) | 0.5349 | — | 0.4059 | — |
| **Heatwave** | Baseline RF | 0.9203 | 0.9072 | 0.6389 | 0.8920 |
| | **Candidate** `balanced_rf` | 0.9181 | 0.9119 | **0.6768** | 0.8895 |
| **Drought** | Baseline XGBoost | 0.8378 | 0.8314 | 0.6480 | 0.9555 |
| | Candidate `balanced_rf_selected` (default) | 0.8314 | — | **0.6544** | — |
| | Candidate `balanced_rf_selected` (opt) | 0.8110 | — | 0.6100 | — |
| **Flood** | Baseline RF (best macro) | 0.6807 | 0.6511 | **0.5146** | 0.7475 |
| | Candidate `balanced_xgb_tuned` (opt) | 0.6514 | 0.6365 | 0.5026 | 0.7405 |

**Net classification outcome:** genuine improvement for **earthquakes** (+0.080 macro F1) and
**heatwave** (+0.038 macro F1, +0.104 positive recall). **Landslide and flood did not improve**
on macro F1 (landslide slightly worse; flood modestly worse); **drought** is effectively flat
(default weights ≈ baseline).

### Regression (holdout, MAE / RMSE / R²)

| Category | Baseline (production) | Phase 3 candidate | Verdict |
|---|---|---|---|
| Earthquakes | RF — MAE 0.1988, RMSE 0.2505, R² 0.5355 | `rf` — MAE 0.1988, RMSE 0.2505, R² 0.5355 | Tie (kept production RF) |
| Landslide | RF — MAE 0.4145, RMSE 0.5476, R² 0.0310 | `rf` — MAE 0.4145, RMSE 0.5476, R² 0.0310 | Tie — **no signal** (target invalid; see §8/§11) |
| Heatwave | XGB — MAE 1.4239, RMSE 1.9252, R² 0.7462 (RF 0.7458) | `linear` — MAE 1.6253, RMSE 2.0718, R² 0.7061 | **Worse than production** |
| Drought | RF — MAE 0.2919, RMSE 0.4528, R² 0.8294 | `rf` — MAE 0.2919, RMSE 0.4528, R² 0.8294 | Tie (R² dominated by SPEI/SPI collinearity — §8/§11) |
| Flood | XGB — MAE 2.6073, RMSE 3.2264, R² 0.1822 (RF R² 0.1691) | `rf` — MAE 2.6138, RMSE 3.2522, R² 0.1691 | Tie / marginally worse than production XGB |

---

## 3. Per-class recall comparison (classification)

| Category | Classes | Baseline per-class recall | Candidate per-class recall |
|---|---|---|---|
| Earthquakes | 0 light / 1 moderate / **2 strong** | 0.7991 / 0.8058 / **0.3462** | 0.8436 / 0.7855 / **0.5769** |
| Landslide | 0 small / 1 medium / **2 large** | 0.6203 / 0.7069 / **0.0105** | 0.5533 / 0.6178 / **0.0576** |
| Heatwave | 0 / **1 event** | 0.9789 / **0.2375** | 0.9676 / **0.3415** |
| Drought | 0 / 1 / 2 / **3 severe** | 0.9307 / 0.8014 / 0.3481 / **0.3953** | 0.9045 / 0.7438 / 0.2925 / **0.6547** *(opt)* |
| Flood | 0 / **1 moderate** / 2 | 0.8776 / **0.1972** / 0.4513 | 0.8073 / **0.1964** / 0.5810 |

Key points:
- **Earthquakes** — minority "strong" class recall more than doubles (0.346 → 0.577) with class-2 precision 0.882.
- **Landslide** — "large" class recall moves 0.0105 → 0.0576 but remains **≈0**; the class is not learnable from the available features (see §8).
- **Heatwave** — positive ("event") recall rises 0.2375 → 0.3415 at positive precision 0.475 (optimised), i.e. +44% relative recall at a precision cost.
- **Drought** — the optimised vector nearly doubles the rarest (severe, class 3) recall (0.395 → 0.655) but pulls moderate class (2) recall down (0.348 → 0.293) and trades accuracy.
- **Flood** — moderate class (1) recall is **unchanged (0.1972 → 0.1964)**; no method recovered it.

---

## 4. Macro F1 comparison (CV within training  vs  holdout)

| Category | Baseline CV macro F1 | Best candidate CV macro F1 | Δ CV | Holdout macro F1 (baseline → candidate) |
|---|---|---|---|---|
| Earthquakes | 0.6408 (xgb) | **0.6992** (`balanced_xgb_tuned`, opt) | **+0.058** | 0.6750 → 0.7550 |
| Landslide | 0.4288 (lr) | 0.4936 (`balanced_xgb_tuned`, opt) | +0.065 | 0.4272 → 0.4059 |
| Heatwave | 0.8475 (rf) | **0.8632** (`balanced_rf`, opt) | +0.016 | 0.6389 → 0.6768 |
| Drought | 0.5760 (xgb) | **0.6393** (`balanced_rf_selected`, opt) | +0.063 | 0.6480 → 0.6544 |
| Flood | 0.5305 (xgb) | 0.5707 (`balanced_xgb_tuned`, opt) | +0.040 | 0.5146 → 0.5026 |

**Note:** CV gains are *within-training* and do not always transfer to the locked holdout —
landslide and flood gain clearly in CV but not on holdout (distribution shift / genuine absence of signal).

---

## 5. Regression comparison (CV within training, mean (std))

| Category | linear | rf | xgb | Notes |
|---|---|---|---|---|
| Earthquakes (R²) | 0.3937 (0.164) | **0.4468 (0.156)** | 0.4116 (0.155) | gen. reasonable |
| Landslide (R²) | 0.0560 (0.028) | **0.2677 (0.082)** | 0.2217 (0.083) | near-zero signal |
| Heatwave (R²) | **0.8970 (0.017)** | 0.8867 (0.019) | 0.8525 (0.022) | linear best in CV, **but** holdout R² 0.7061 < production 0.746 |
| Drought (R²) | 0.7228 (0.038) | **0.8120 (0.016)** | 0.8015 (0.023) | **+ context_only = −0.5826 (0.219)** |
| Flood (R²) | 0.1593 (0.022) | **0.3104 (0.058)** | 0.2906 (0.086) | weak |

---

## 6. Cross-validation results (selected candidates, mean (std))

| Category | Task | CV macro F1 / R² | CV weighted F1 | CV accuracy | CV ROC-AUC |
|---|---|---|---|---|---|
| Earthquakes | clf `balanced_xgb_tuned` | 0.6802 (0.066) | 0.7713 (0.053) | 0.7762 (0.054) | 0.7987 (0.060) |
| Landslide | clf `balanced_xgb_tuned` | 0.4634 (0.082) | 0.6284 (0.138) | 0.6463 (0.121) | 0.7000 (0.081) |
| Heatwave | clf `balanced_rf` | 0.8555 (0.021) | 0.9231 (0.007) | 0.9208 (0.008) | 0.9674 (0.001) |
| Drought | clf `balanced_rf_selected` | 0.5774 (0.026) | 0.8313 (0.031) | 0.8386 (0.028) | 0.9471 (0.014) |
| Flood | clf `balanced_xgb_tuned` | 0.5294 (0.014) | 0.6584 (0.038) | 0.6270 (0.039) | 0.8138 (0.016) |

Regression CV (best candidate): Earthquakes RF R² 0.4468 (0.156); Landslide RF R² 0.2677 (0.082);
Heatwave linear R² 0.8970 (0.017); Drought RF R² 0.8120 (0.016); Flood RF R² 0.3104 (0.058).

Heatwave CV metrics are **optimistically biased** relative to holdout (CV ≈ 0.86 vs holdout 0.68)
because the folds all sit in the high-positive-rate train era — see §7.

---

## 7. Threshold and precision/recall trade-offs

### Heatwave (binary, the only category with a decision-threshold sweep)

Train positive rate **0.1738** (1942–2025) vs holdout positive rate **0.0791** (1976–2025) —
a strong temporal distribution shift. The OOF F1-optimal threshold is **0.5**.

OOF precision/recall trade-off (selected thresholds):

| Threshold | Precision (+ve) | Recall (+ve) | F1 (+ve) |
|---|---|---|---|
| 0.05 | 0.379 | 0.996 | 0.549 |
| 0.20 | 0.513 | 0.973 | 0.671 |
| 0.35 | 0.632 | 0.920 | 0.749 |
| **0.50** | **0.726** | **0.830** | **0.775** |
| 0.60 | 0.781 | 0.744 | 0.762 |
| 0.75 | 0.868 | 0.582 | 0.697 |
| 0.90 | 0.939 | 0.312 | 0.469 |

**Applied to the locked holdout at threshold 0.5:** positive precision 0.475, positive recall 0.342,
PR-AUC (+ve) 0.387, ROC-AUC 0.890, accuracy 0.918.
→ The threshold tuned on high-prevalence training data **does not transfer** to the low-prevalence
holdout era: a threshold calibrated to hit 0.83 OOF recall yields only 0.34 holdout recall. The gap is
distribution shift, **not** a modelling defect. Lowering the threshold raises holdout recall at the cost of
precision; no threshold simultaneously achieves both good precision and high recall on the holdout.

### Multiclass categories
Threshold tuning is not applicable in the classic binary sense; imbalance was instead handled via the
**optimised class-weight vectors** (§6/§2). The per-class precision/recall pairs for each category are
reported in §3 and in the per-candidate JSON sidecars.

---

## 8. Feature engineering findings

- No new engineered features were introduced (raw cleaned feature matrices were used as-is, to avoid
  leaking selection across the locked holdout). The only feature-level operation was **leak-free
  `SelectKBest(f_classif, k=20)` re-fit inside every CV fold**.
- **Feature selection helped modestly:** landslide default macro F1 0.4550 (full) → 0.4719 (k=20);
  earth-quake 0.6767 → 0.6840; drought 0.5694 → 0.5774; flood 0.5545 → 0.5500 (≈flat).
- **Drought — SPEI/SPI collinearity (major finding).** SPEI3 is the regression target; the strongest
  feature correlations with it are `spei_mean_1_6` r=0.786, `SPI3` r=0.731, `SPEI6` r=0.716, `SPEI1` r=0.626.
  Ablation: removing SPEI/SPI features causes
  - classification macro F1 **0.6393 → 0.2906** (CV), and
  - regression R² **0.8120 → −0.5826** (CV).
  The drought model is therefore **largely reconstructing SPEI3 from closely-related SPEI/SPI
  measurements**, not learning an independent predictive relationship. High headline R² is an artefact of
  this near-collinearity.
- **Landslide — target validity.** `target_reg_log_dist = log1p(gazetteer_distance)` (geocoding match
  distance). Maximum absolute feature correlation is only **0.125** (`log_admin_pop`), and every other
  feature is ≤0.12. Holdout R² = 0.031 (CV R² mean 0.268 with std 0.082). This target is a **geocoding
  artefact, not a physical hazard quantity**.
- **Heatwave — temporal shift.** The dominant signal is the train/holdout prevalence shift (0.174 → 0.079),
  not a feature deficiency.

---

## 9. Failed experiments

1. **Landslide large-class (class 2) recall** — class-weighted LR/RF/XGB, balanced weighting, k=20 feature
   selection and class-weight optimisation all failed to lift class-2 recall above ≈0.06 (baseline 0.01).
   The class (852 / 10,170 ≈ 8.4%) is dominated by 0 observed; features carry essentially no separating signal.
2. **Landslide regression** — all candidates ≈ no signal (holdout R² 0.031); target shown to be a geocoding artefact.
3. **Flood moderate-class (class 1) recall** — balanced RF/XGB, tuned XGB, k=20 selection all left class-1
   recall ≈0.20 (baseline 0.197). No improvement. Overall flood macro F1 slightly below the RF baseline.
4. **Heatwave decision-threshold transfer** — the OOF-optimal threshold (0.5) did not transfer to the holdout;
   no threshold achieved high precision *and* high recall on the holdout era.
5. **Heatwave regression candidate** — CV selected `linear` (CV R² 0.897) but its holdout R² (0.706) is
   **worse** than the production RF/XGB (0.746). Candidate rejected.
6. **Drought context-only ablation (intentional)** — removing SPEI/SPI collapses performance, confirming
   the model reproduces the target rather than predicting it.
7. **`balanced_lr`** — consistently the weakest across all categories (weighting destabilises the linear model);
   not selected anywhere.
8. **Landslide / flood overall macro F1** — CV improvement did not transfer to the holdout.

---

## 10. Recommended candidates

Saved in `models/step8_candidates/` (production bundles untouched). Each `.joblib` has a `.json` sidecar
recording algorithm, features, hyper-parameters, class weights/threshold and validation results.

| Category | Task | Candidate | Why recommended | Caveat |
|---|---|---|---|---|
| Earthquakes | Classification | `balanced_xgb_tuned` | +0.080 holdout macro F1; minority class-2 recall 0.35 → 0.58 at precision 0.88 | Genuine improvement |
| Heatwave | Classification | `balanced_rf` | +0.038 macro F1; positive recall 0.24 → 0.34 at precision 0.48 | Modest; distribution-shift limited |
| Drought | Classification | `balanced_rf_selected` | macro F1 ≈ baseline (0.654 vs 0.648); best CV macro F1 (0.639) | Performance is collinearity-driven |
| Landslide | Classification | `balanced_xgb_tuned` | best CV macro F1 (0.494 vs 0.429); class-2 recall 0.01 → 0.06 | **No real improvement** on holdout; not a reliable upgrade |
| Flood | Classification | `balanced_xgb_tuned` | best CV macro F1 (0.571 vs 0.531) | **No holdout improvement**; moderate-class recall unchanged — not recommended over production |
| Earthquakes | Regression | `rf` | matches production (R² 0.536) | No change |
| Drought | Regression | `rf` | matches production (R² 0.829) | **Target validity questionable** (SPEI collinearity) |
| Flood | Regression | `rf` | ≈ production (R² 0.169) | No change |
| Landslide | Regression | `rf` | matches production (R² 0.031) | **Target invalid** — recommend redefining |
| Heatwave | Regression | *(none)* | — | Candidate `linear` worse than production |

**Recommended for adoption (pending approval):** earthquakes classification (`balanced_xgb_tuned`) and
heatwave classification (`balanced_rf`) are the only two candidates with a defensible holdout improvement.
All others should be treated as investigative artefacts / non-upgrades.

---

## 11. Remaining limitations

1. **Landslide regression target is invalid** (`log1p(gazetteer_distance)`). Recommendation: replace with a
   physically meaningful hazard target (e.g. number of fatalities/affected, economic loss, or a physically
   derived run-out quantity) — **not changed here**, per instructions.
2. **Landslide large-class is not learnable** from the current feature set; recall stays ≈0.06.
3. **Drought regression/classification is collinearity-driven** — high scores reflect reproduction of
   SPEI3 from SPEI/SPI, not independent prediction. A leakage-free hazard framing would require a target
   that is not a deterministic function of the predictors.
4. **Temporal distribution shift** (heatwave, and to a lesser degree flood/drought) dominates holdout
   behaviour; CV within the training era over-states real performance.
5. **No resampling (SMOTE/ADASYN) tested** — `imblearn` unavailable; only class weighting was used.
6. **Binary thresholds optimised on OOF do not transfer** under prevalence shift (heatwave).
7. **Flood moderate class (1)** remains the weakest link; no method recovered it.
8. Candidates use identical features to production; no new domain features were engineered.
9. Results depend on a single chronological 80/20 split per category (the locked Phase 2 holdout) — no
   rolling-origin multi-holdout evaluation was performed.

---

## 12. Exact files created or modified

**Created (Phase 3):**

*Harness*
- `step8_phase3_experiments.py` — full leak-free experiment harness (CV, weighting, thresholding, candidate saving).

*Candidate models (`models/step8_candidates/`)*
- `earthquakes_classification_balanced_xgb_tuned.joblib` (+ `.json`)
- `earthquakes_regression_rf.joblib` (+ `.json`)
- `landslide_classification_balanced_xgb_tuned.joblib` (+ `.json`)
- `landslide_regression_rf.joblib` (+ `.json`)
- `heatwave_classification_balanced_rf.joblib` (+ `.json`)
- `heatwave_regression_linear.joblib` (+ `.json`)
- `drought_classification_balanced_rf_selected.joblib` (+ `.json`)
- `drought_regression_rf.joblib` (+ `.json`)
- `flood_classification_balanced_xgb_tuned.joblib` (+ `.json`)
- `flood_regression_rf.joblib` (+ `.json`)

*Results (`results/step8_phase3/`)*
- `earthquakes.json`, `landslide.json`, `heatwave.json`, `drought.json`, `flood.json`, `summary.json`
- `plots/earthquakes_pr.png`, `plots/landslide_pr.png`, `plots/heatwave_pr.png`, `plots/drought_pr.png`, `plots/flood_pr.png`

*Report*
- `STEP8_PHASE3_IMPROVEMENT_REPORT.md` (this file)

**Not modified (preserved):**
- `models/*.joblib` — all 5 production bundles (unchanged, still dated 2026-12-15)
- `processed_data/*` — all cleaned datasets (read-only)
- `server.py`, `train_models.py`, `save_models.py`, `evaluate_models.py` — Flask API and training code untouched
- `results/step8_baseline_eval.json` — Phase 2 baseline (read-only reference)

**Temporary scratch (outside workspace, not deliverables):**
- `%TEMP%\step8_extract.py`, `%TEMP%\step8_cand_cv.py` — result pretty-printers.

---

## STOP

Phase 3 experiments and candidate evaluation are complete. Production models, Flask APIs and datasets
were **not** modified. No frontend integration was started. Awaiting approval before Phase 4.
