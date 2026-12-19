# DISASTER AI — Step 8, Phase 5: Final ML Evaluation and Reporting

**Date:** 2026-12-16
**Scope:** Read-only, post-integration final scientific/technical evaluation of the deployed ML system.
**Status:** Phase 5 complete. No models were trained, tuned, or modified in this phase.

---

## 0. Integrity guardrails observed in this phase

| Rule | Status |
|---|---|
| Do not train or tune models | Respected — read-only inspection of persisted bundles |
| Do not change thresholds or hyperparameters | Respected — no writes to any model file |
| Do not use the final holdout for further model selection | Respected — holdout metrics are **read back** from already-recorded results only |
| Use existing recorded evaluation results | Respected — sources: `results/step8_baseline_eval.json`, `models/step8_candidates/*.json`, `results/step8_phase3/summary.json` |
| Do not modify frontend / API schema / production models / datasets / DB | Respected — verified below |

Artifacts produced by this phase:

- [step8_phase5_evaluate.py](file:///c:/Users/kasvii/Desktop/project%20ML%20WEB%20AND%20HCI/step8_phase5_evaluate.py) — read-only driver
- [model_inventory.json](file:///c:/Users/kasvii/Desktop/project%20ML%20WEB%20AND%20HCI/results/step8_phase5/model_inventory.json) — bundle inventory + identity audit vs backup
- [final_ml_metrics.csv](file:///c:/Users/kasvii/Desktop/project%20ML%20WEB%20AND%20HCI/results/step8_phase5/final_ml_metrics.csv) — consolidated metrics (55 rows)
- This report

---

## 1. Deployed model verification

All five production bundles were loaded and inspected: `models/<disaster>_bundle.joblib`.
Each bundle exposes exactly **4 classifier slots** and **4 regressor slots** and a fixed ordered feature list (`features`) with `defaults`.

### 1.1 Bundle structure (confirmed)

| Disaster | Features | Classifier slots | Regressor slots |
|---|---|---|---|
| earthquakes | 22 | LR / DT / RF / XGBoost | LR / DT / RF / XGBoost |
| landslide | 64 | LR / DT / RF / XGBoost | LR / DT / RF / XGBoost |
| heatwave | 18 | LR / DT / RF / XGBoost | LR / DT / RF / XGBoost |
| drought | 24 | LR / DT / RF / XGBoost | LR / DT / RF / XGBoost |
| flood | 37 | LR / DT / RF / XGBoost | LR / DT / RF / XGBoost |

### 1.2 The two integrated models (confirmed)

- **Earthquakes `classifiers["XGBoost"]`** now holds the Phase 4 candidate **`balanced_xgb_tuned`**, wrapped in `WeightedDecisionClassifier` (inner estimator `XGBClassifier`, cost-sensitive class-weight/decision vector **`[0.8, 0.4, 2.5]`**). Detected as changed via type transition `XGBClassifier → WeightedDecisionClassifier`.
- **Heatwave `classifiers["Random Forest"]`** now holds the Phase 4 candidate **`balanced_rf`** (`RandomForestClassifier`, `class_weight="balanced_subsample"`). Detected as changed via hyper-parameter signature (`class_weight` None → `balanced_subsample`).

### 1.3 Identity audit vs the pre-integration backup

Backup: `models/production_backup_20261216_014647`.

Identity is proven by **on-disk file SHA-256** plus **semantic equality** (estimator type, `get_params`, predicted labels, and `predict_proba` on a 200-row probe).

| Disaster | Bundle file identical to backup | Slots changed | Slots unchanged | features unchanged | defaults unchanged |
|---|---|---|---|---|---|
| earthquakes | No | `XGBoost` | 7 | Yes | Yes |
| landslide | **Yes** | — | 8 | Yes | Yes |
| heatwave | No | `Random Forest` | 7 | Yes | Yes |
| drought | **Yes** | — | 8 | Yes | Yes |
| flood | **Yes** | — | 8 | Yes | Yes |

**Exactly two slots changed; landslide/drought/flood bundles are byte-identical to the backup.** All other classification models and *all* regression models are unchanged.

> Note on methodology: pickle-byte hashing (`hashlib.digest` of a re-serialized object) is **not byte-stable** across loads for `RandomForest`/`XGBoost` (nondeterministic internal ordering), so identity was proven via file-level hash + semantic comparison, not pickle-byte equality.

### 1.4 Feature order, preprocessing, schemas, API compatibility

- Feature lists and `defaults` are unchanged for all five bundles (verified element-wise).
- Preprocessing remains embedded in `Pipeline` objects for the Logistic Regression slots; tree/boosted slots consume the same ordered feature frame.
- Prediction schemas are unchanged — confirmed live (Section 5): every `/api/predict/<disaster>` response is schema-complete.

---

## 2. Consolidated model performance

**All figures below are holdout metrics on the chronological 80/20 split** (`iloc[:int(n*0.8)]`), read back from `results/step8_baseline_eval.json` and the Phase 3/4 candidate sidecars. **Nothing was re-trained or re-scored.** Full machine-readable table: [final_ml_metrics.csv](file:///c:/Users/kasvii/Desktop/project%20ML%20WEB%20AND%20HCI/results/step8_phase5/final_ml_metrics.csv).

### 2.1 Classification — deployed slots (sorted by macro-F1 within each disaster)

| Disaster | Slot | Acc | Prec(macro) | Rec(macro) | **F1(macro)** | ROC-AUC | Per-class recall |
|---|---|---|---|---|---|---|---|
| earthquakes | XGBoost *(deployed)* | 0.8247 | 0.8047 | 0.7353 | **0.7550** | 0.8910 | [0.844, 0.786, 0.577] |
| earthquakes | Random Forest | 0.8149 | 0.8365 | 0.5789 | 0.5859 | 0.8789 | [0.845, 0.777, 0.115] |
| earthquakes | Decision Tree | 0.7349 | 0.6141 | 0.5518 | 0.5604 | 0.7627 | [0.775, 0.649, 0.231] |
| earthquakes | Logistic Regression | 0.7812 | 0.8053 | 0.5181 | 0.5287 | 0.8366 | [0.848, 0.629, 0.077] |
| heatwave | **Random Forest** *(deployed)* | 0.9181 | 0.7100 | 0.6546 | **0.6768** | 0.8895 | [0.968, 0.342] |
| heatwave | Logistic Regression | 0.9067 | 0.6756 | 0.6657 | 0.6704 | 0.8703 | [0.952, 0.379] |
| heatwave | Decision Tree | 0.9063 | 0.6580 | 0.6207 | 0.6359 | 0.7046 | [0.960, 0.282] |
| heatwave | XGBoost | 0.9202 | 0.7128 | 0.6020 | 0.6325 | 0.8775 | [0.980, 0.224] |
| drought | XGBoost | 0.8378 | 0.7016 | 0.6189 | **0.6480** | 0.9555 | [0.931, 0.801, 0.348, 0.395] |
| drought | Random Forest | 0.8381 | 0.7132 | 0.5985 | 0.6340 | 0.9557 | [0.936, 0.802, 0.353, 0.304] |
| drought | Decision Tree | 0.7908 | 0.5828 | 0.5470 | 0.5605 | 0.8639 | [0.903, 0.724, 0.292, 0.269] |
| drought | Logistic Regression | 0.7957 | 0.5837 | 0.5370 | 0.5285 | 0.9236 | [0.906, 0.771, 0.064, 0.408] |
| flood | Random Forest | 0.6807 | 0.5448 | 0.5087 | **0.5146** | 0.7475 | [0.878, 0.197, 0.451] |
| flood | XGBoost | 0.6772 | 0.5354 | 0.4996 | 0.5024 | 0.7512 | [0.881, 0.176, 0.442] |
| flood | Decision Tree | 0.6291 | 0.4770 | 0.4752 | 0.4734 | 0.6891 | [0.802, 0.217, 0.406] |
| flood | Logistic Regression | 0.6753 | 0.5493 | 0.4538 | 0.4648 | 0.6437 | [0.924, 0.090, 0.348] |
| landslide | Logistic Regression | 0.6008 | 0.7389 | 0.4459 | **0.4272** | 0.7142 | [0.620, 0.707, 0.011] |
| landslide | Random Forest | 0.5541 | 0.3902 | 0.4119 | 0.3833 | 0.6750 | [0.450, 0.786, 0.000] |
| landslide | XGBoost | 0.5315 | 0.5961 | 0.3982 | 0.3726 | 0.6475 | [0.415, 0.769, 0.011] |
| landslide | Decision Tree | 0.4499 | 0.3707 | 0.3512 | 0.3417 | 0.5412 | [0.350, 0.640, 0.063] |

> **Earthquake "XGBoost (deployed)" row** reflects the Phase 4 candidate under its **optimised per-class decision rule** (cost-sensitive), not raw `argmax`. See §3.
> **Heatwave "Random Forest (deployed)" row** is the `balanced_rf` candidate; for this model `holdout_default == holdout_optimized` (its decision-rule optimisation found no change), so the deployed value equals the candidate's reported `holdout_default`.

### 2.2 Classification — baseline vs selected candidate (the two integrated slots)

| Disaster / slot | Model | Acc | F1(macro) | ROC-AUC | Δ F1(macro) |
|---|---|---|---|---|---|
| earthquakes / XGBoost | **before** (production) | 0.7924 | 0.6750 | 0.8827 | — |
| earthquakes / XGBoost | candidate raw `argmax` | 0.7574 | 0.6257 | 0.8910 | **−0.0493** |
| earthquakes / XGBoost | **candidate optimised (deployed)** | 0.8247 | **0.7550** | 0.8910 | **+0.0800** |
| heatwave / Random Forest | **before** (production) | 0.9203 | 0.6389 | 0.8920 | — |
| heatwave / Random Forest | **candidate (deployed)** | 0.9181 | **0.6768** | 0.8895 | **+0.0379** |

### 2.3 Classification — non-integrated Phase 3 candidates (recorded, contextual only)

| Disaster | Candidate | Variant | Acc | F1(macro) | ROC-AUC |
|---|---|---|---|---|---|
| drought | `balanced_rf_selected` (SelectKBest k=20 + balanced RF) | raw `argmax` | 0.8314 | 0.6544 | 0.9523 |
| drought | `balanced_rf_selected` | optimised rule | 0.8110 | 0.6100 | 0.9523 |
| landslide | `balanced_xgb_tuned` | raw `argmax` | 0.5590 | 0.4072 | 0.6386 |
| landslide | `balanced_xgb_tuned` | optimised rule | 0.5349 | 0.4059 | 0.6386 |
| flood | `balanced_xgb_tuned` | raw `argmax` | 0.4979 | 0.4621 | 0.7405 |
| flood | `balanced_xgb_tuned` | optimised rule | 0.6514 | 0.5026 | 0.7405 |

> The landslide and flood candidates were **not integrated** in Phase 4 (only earthquakes + heatwave were approved) because they did not beat the deployed defaults on macro-F1.

### 2.4 Regression — all deployed slots (holdout)

| Disaster | Slot | R² | MAE | RMSE | Best in bundle |
|---|---|---|---|---|---|
| earthquake | Linear Regression | 0.2817 | 0.2510 | 0.3115 | |
| earthquake | Decision Tree Regressor | 0.3134 | 0.2367 | 0.3046 | |
| earthquake | **Random Forest Regressor** | **0.5355** | 0.1988 | 0.2505 | ✔ |
| earthquake | XGBoost Regressor | 0.5314 | 0.1989 | 0.2516 | |
| landslide | Linear Regression | −0.1545 | 0.4118 | 0.5978 | |
| landslide | Decision Tree Regressor | −0.7122 | 0.4975 | 0.7280 | |
| landslide | **Random Forest Regressor** | **0.0310** | 0.4145 | 0.5476 | ✔ (weak) |
| landslide | XGBoost Regressor | −0.1754 | 0.4759 | 0.6031 | |
| heatwave | Linear Regression | 0.7061 | 1.6253 | 2.0718 | |
| heatwave | Decision Tree Regressor | 0.6636 | 1.6147 | 2.2165 | |
| heatwave | Random Forest Regressor | 0.7458 | 1.4317 | 1.9266 | |
| heatwave | **XGBoost Regressor** | **0.7462** | 1.4239 | 1.9252 | ✔ |
| drought | Linear Regression | 0.7443 | 0.3933 | 0.5543 | |
| drought | Decision Tree Regressor | 0.7669 | 0.3508 | 0.5293 | |
| drought | **Random Forest Regressor** | **0.8294** | 0.2919 | 0.4528 | ✔ |
| drought | XGBoost Regressor | 0.8272 | 0.3047 | 0.4556 | |
| flood | Linear Regression | 0.1686 | 2.7929 | 3.2531 | |
| flood | Decision Tree Regressor | 0.0930 | 2.7347 | 3.3978 | |
| flood | Random Forest Regressor | 0.1691 | 2.6138 | 3.2522 | |
| flood | **XGBoost Regressor** | **0.1822** | 2.6073 | 3.2264 | ✔ |

### 2.5 Strongest and weakest models (with evidence)

- **Strongest classifier (deployed):** heatwave `Random Forest` — F1(macro) **0.6768**, ROC-AUC 0.8895 on 10 333 rows. Earthquake `XGBoost` reaches a higher macro-F1 (**0.7550**) but only under a cost-sensitive decision rule (see §3), so its headline number is not a plain-`argmax` result.
- **Weakest classifier (deployed):** landslide `Logistic Regression` — F1(macro) **0.4272**, with class-2 recall **0.011** (the largest-scale class is almost never recovered). Landslide as a category is the weakest across all four algorithms (best macro-F1 = 0.4272).
- **Strongest regressor:** drought `Random Forest Regressor` — R² **0.8294**, MAE 0.2919.
- **Weakest regressor:** landslide `Random Forest Regressor` — R² **0.0310**; the other three landslide regressors are *negative* R², i.e. worse than predicting the mean.

### 2.6 Unavailable / non-reproducible metrics (explicitly marked)

- **Regression `n_test_rows`:** the recorded sources do not store the per-model test-row counts for regressors → left **blank** in the CSV rather than invented.
- **Confusion matrices:** recorded for the baseline holdout models in `step8_baseline_eval.json`; they are **not** re-derived here (doing so would re-touch the holdout). They are available in that file for all five disasters.
- **ROC-AUC for the integrated earthquake/heatwave candidates:** recorded once (0.8910 / 0.8895) from the candidate sidecars; **not recomputed**.
- **Independent re-scoring of the integrated bundles on the holdout:** deliberately **not performed** to preserve holdout integrity (see §4).

---

## 3. Important limitations (explicitly documented)

1. **Earthquake XGBoost cost-sensitive decision rule.** The deployed earthquake `XGBoost` slot is a `WeightedDecisionClassifier` whose macro-F1 gain comes from applying an optimised per-class decision-weight vector to `predict_proba` — **not** from plain `argmax`. Its raw-`argmax` performance is **0.6257 macro-F1** (Acc 0.7574), *worse* than the previous production XGBoost (0.6750). Only the cost-sensitive rule lifts it to **0.7550**. The rule trades class-2 (rare, highest-severity) recall up to 0.577 while keeping accuracy 0.8247. Any consumer that bypasses the wrapper's `predict()` and takes `argmax(predict_proba)` will see the weaker 0.6257 behaviour.
2. **Earthquake XGBoost is NOT the default estimator.** The application's default classifier for earthquakes remains **Random Forest** (macro-F1 0.5859, the highest accuracy 0.8149). XGBoost is served only when explicitly selected (`clf_model="XGBoost"`). This is an intentional, conservative default choice.
3. **Heatwave class imbalance and train/holdout distribution shift.** The heatwave label is imbalanced (≈ 84 % majority class in the clean data). The `balanced_rf` class weighting lifts minority-class recall from **0.2375 → 0.3415**, but the raw holdout label distribution differs from the training window, so minority recall remains moderate (≈ 0.34). Macro-F1 (0.6768) is the meaningful headline; plain accuracy (0.9181) is inflated by the majority class.
4. **Flood classification weakness.** Best deployed flood model reaches only F1(macro) 0.5146 (Random Forest). The middle class is poorly separated (class-1 recall ≈ 0.20); the three-class problem has heavy overlap and the candidate `balanced_xgb_tuned` did not beat the default (0.5026 optimised). Flood is the second-weakest category.
5. **Landslide classification weakness.** All four landslide classifiers are weak (best macro-F1 0.4272). The highest-scale class is essentially unrecoverable (class-2 recall 0.000–0.063 across models). The signal in the landslide feature set is insufficient to separate severity scale.
6. **Drought dependence on correlated SPEI/SPI features.** The drought feature set contains strongly correlated moisture indices (`SPEI1/6/12`, `SPI1/3/6/12`, plus derived trends/means). This collinearity inflates apparent importance (e.g. top RF features are SPEI-family) and makes the high ROC-AUC (≈ 0.956) partly self-referential — the model is largely re-predicting a thresholded version of the same moisture indices used as inputs.
7. **Landslide regression target is questionable.** The landslide regressor predicts `target_reg_log_dist` (`log` of a proximity/distance quantity; range 0–5.38, median 1.98). Its only positive R² is **0.0310** (Random Forest); Linear/DT/XGB are **negative**. A near-zero (or negative) R² indicates the target carries little predictable signal from the available features, so the landslide regression output should be treated as low-confidence.
8. **Generalization caveat.** All numbers are from a single chronological 80/20 holdout spanning the dataset's temporal range; there is no independent external validation set. Distributions shift over time (notably heatwave), so holdout metrics are optimistic relative to future unseen data.

---

## 4. Evaluation-integrity protection

- No model was trained, tuned, refit, or written during Phase 5. The driver only `joblib.load`s bundles and compares them to the backup.
- No threshold or hyper-parameter was altered.
- The final holdout was **not** reused to make or revise model-selection decisions. Selection decisions were frozen in Phase 4; this phase only **reports** the already-recorded holdout figures.
- Metrics that could **not** be independently reproduced without re-scoring the holdout — i.e. recomputing the integrated bundles' holdout macro-F1/AUC — were **left as the recorded values** and this limitation is stated here (§2.6), rather than regenerating them.

---

## 5. Application integration verification (live HTTP)

Server run on `http://127.0.0.1:5000`. Existing suite `step8_phase4_live_verify.py` was executed unchanged.

**Result: 50 passed / 0 failed.** Highlights:

- `GET /api/health` → 200, reports all five loaded models.
- Authenticated session established; unauthenticated prediction correctly returns **401**.
- `GET /api/models` → all five disasters expose **4 classifier + 4 regressor slots** (unchanged).
- Default prediction for **all five** disasters → 200, **schema-complete** (`disaster, timestamp, classification, regression, input_features, disclaimer` all present).
- Earthquake `clf_model="XGBoost"` served and is the model actually used; probabilities sum to 1; the retained Random Forest slot still serves.
- Heatwave default model is **Random Forest** (the integrated candidate).
- Feature importance (incl. the wrapped XGBoost) still exposed; batch CSV prediction works; invalid/edge inputs handled gracefully.

No frontend, API-schema, model, dataset, or DB changes were made.

---

## 6. Final safety checks

| Suite | Result |
|---|---|
| `step8_phase4_live_verify.py` (ML API) | **50 / 0** |
| `test_auth.py` (auth + access control) | **37 / 0** |
| `test_crud.py` (records CRUD) | **94 / 0** |
| `test_map.py` (GIS map) | **84 / 0** |
| `test_integration.py` (9 integration suites) | **100 % success** |
| `verify_all.py` (dataset integrity) | All 5 clean CSVs present, shapes/features/targets as expected, 0 nulls |
| `test_e2e_browser.py` (Playwright/Chromium) | **53 / 0**, 0 unexpected console/page/network/API errors |

**Database integrity (before → after tests):**

- SAMPLE records: **17 → 17** (unchanged)
- Demo accounts present and intact: `demo.analyst@disaster.ai` (role `user`), `demo.admin@disaster.ai` (role `admin`)
- Test suites created and cleaned up their own temporary records/users.

**Model/dataset integrity:** the identity audit (§1.3) proves only the two intended slots changed vs the backup; landslide/drought/flood bundles are byte-identical; no dataset file was modified.

---

## 7. Final model-selection summary

| Disaster | Deployed classifier (default) | Integrated this cycle | Best deployed macro-F1 | Notes |
|---|---|---|---|---|
| **earthquakes** | **Random Forest** (default) | `XGBoost` slot ← `balanced_xgb_tuned` | 0.7550 (XGBoost, cost-sensitive) | XGBoost only via explicit selection; default stays RF |
| **heatwave** | **Random Forest** ← `balanced_rf` | yes | 0.6768 | minority recall 0.2375 → 0.3415 |
| **landslide** | Logistic Regression | none | 0.4272 | candidate not integrated (did not beat default) |
| **drought** | XGBoost | none | 0.6480 | candidate `balanced_rf_selected` not integrated |
| **flood** | Random Forest | none | 0.5146 | candidate not integrated |

**Regression (deployed, no changes):** earthquake → Random Forest Regressor (R² 0.5355); landslide → Random Forest Regressor (R² 0.0310, weak); heatwave → XGBoost Regressor (R² 0.7462); drought → Random Forest Regressor (R² 0.8294); flood → XGBoost Regressor (R² 0.1822).

---

## 8. Future-improvement recommendations

1. **Earthquake XGBoost:** document and enforce the cost-sensitive wrapper across all consumers (never `argmax(predict_proba)`); consider promoting it to default only if the decision-rule gain is validated on a fresh, independent holdout.
2. **Heatwave:** add class-weight tuning + periodic retraining to track distribution shift; report macro-F1, not accuracy.
3. **Landslide classification/regression:** revisit feature engineering and label definition; the current features cannot separate severity scale, and the regression target yields ≈ 0 R².
4. **Flood:** address middle-class overlap (finer target definition or ordinal modelling) before further tuning.
5. **Drought:** de-correlate SPEI/SPI features (regularisation, PCA, or feature selection) to avoid self-referential performance.
6. **Protocol:** adopt a frozen test set that is *never* touched post-selection, plus an external validation set, and store per-model `n_test_rows`/confusion matrices in a single machine-readable file so future audits need no re-scoring.

---

## 9. Deliverables

- [STEP8_PHASE5_FINAL_ML_EVALUATION_REPORT.md](file:///c:/Users/kasvii/Desktop/project%20ML%20WEB%20AND%20HCI/STEP8_PHASE5_FINAL_ML_EVALUATION_REPORT.md) — this report
- [final_ml_metrics.csv](file:///c:/Users/kasvii/Desktop/project%20ML%20WEB%20AND%20HCI/results/step8_phase5/final_ml_metrics.csv) — consolidated ML metrics (55 rows)
- [model_inventory.json](file:///c:/Users/kasvii/Desktop/project%20ML%20WEB%20AND%20HCI/results/step8_phase5/model_inventory.json) — bundle inventory + identity audit
- [step8_phase5_evaluate.py](file:///c:/Users/kasvii/Desktop/project%20ML%20WEB%20AND%20HCI/step8_phase5_evaluate.py) — reproducible read-only evaluation driver

---

## 10. Unresolved issues / limitations

- Regression per-model `n_test_rows` is not recorded in the source artifacts (marked blank, not invented).
- Integrated-bundle holdout metrics were **not** independently recomputed (deliberate, to protect holdout integrity); their reported values are the recorded Phase 3/4 figures.
- Landslide regression and landslide/flood classification remain scientifically weak (documented above) and are the top candidates for future work.
- `users_total` in the DB increased during testing (test sign-ups not fully cleaned by the suites); the **17 SAMPLE records and both demo accounts are unchanged**, which is the required invariant.

**Phase 5 is complete. Stopping here — no UI redesign, deployment, or Phase 6 initiated, pending approval.**
