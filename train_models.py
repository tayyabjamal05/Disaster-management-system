from pathlib import Path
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
)
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor

try:
    from xgboost import XGBClassifier, XGBRegressor
    HAS_XGB = True
except ImportError:
    HAS_XGB = False
    print("[Warning] xgboost not installed. Install with: pip install xgboost")

DATASETS = {
    "earthquakes": ("processed_data/earthquakes_clean.csv", "target_class_severity", "target_reg_mag"),
    "landslide": ("processed_data/landslide_clean.csv", "target_class_size", "target_reg_log_dist"),
    "heatwave": ("processed_data/heatwave_clean.csv", "target_class_heatwave", "target_reg_tmax"),
    "drought": ("processed_data/drought_clean.csv", "target_class_drought", "target_reg_spei3"),
    "flood": ("processed_data/flood_clean.csv", "target_class_severity", "target_reg_log_affected"),
}


def get_classifiers(n_classes: int, random_state: int = 42):
    models = {
        "Logistic Regression": make_pipeline(
            StandardScaler(),
            LogisticRegression(C=2.0, max_iter=2000, random_state=random_state),
        ),
        "Decision Tree": DecisionTreeClassifier(
            max_depth=14, min_samples_leaf=5, random_state=random_state
        ),
        "Random Forest": RandomForestClassifier(
            n_estimators=200, max_depth=20, min_samples_leaf=3, n_jobs=-1, random_state=random_state
        ),
    }
    if HAS_XGB:
        xgb_kwargs = dict(
            n_estimators=250,
            max_depth=7,
            learning_rate=0.07,
            subsample=0.85,
            colsample_bytree=0.85,
            min_child_weight=3,
            reg_alpha=0.1,
            reg_lambda=1.0,
            random_state=random_state,
            n_jobs=-1,
            eval_metric="mlogloss" if n_classes > 2 else "logloss",
        )
        models["XGBoost"] = XGBClassifier(**xgb_kwargs)
    return models


def get_regressors(random_state: int = 42):
    models = {
        "Linear Regression": make_pipeline(StandardScaler(), LinearRegression()),
        "Decision Tree Regressor": DecisionTreeRegressor(
            max_depth=12, min_samples_leaf=8, random_state=random_state
        ),
        "Random Forest Regressor": RandomForestRegressor(
            n_estimators=200, max_depth=20, min_samples_leaf=3, n_jobs=-1, random_state=random_state
        ),
    }
    if HAS_XGB:
        models["XGBoost Regressor"] = XGBRegressor(
            n_estimators=250,
            max_depth=7,
            learning_rate=0.07,
            subsample=0.85,
            colsample_bytree=0.85,
            min_child_weight=3,
            reg_alpha=0.1,
            reg_lambda=1.0,
            random_state=random_state,
            n_jobs=-1,
        )
    return models


def main():
    out_dir = Path("results")
    out_dir.mkdir(exist_ok=True)

    clf_rows = []
    reg_rows = []

    for name, (csv_path, cls_col, reg_col) in DATASETS.items():
        fpath = Path(csv_path)
        if not fpath.exists():
            print(f"[Skip] Missing {fpath}")
            continue

        df = pd.read_csv(fpath)
        feature_cols = [c for c in df.columns if c not in {cls_col, reg_col}]

        X = df[feature_cols].apply(pd.to_numeric, errors="coerce").fillna(0.0)
        y_cls = df[cls_col].astype(int)
        y_reg = pd.to_numeric(df[reg_col], errors="coerce").fillna(0.0)

        # Chronological / ordered 80/20 split (no shuffle)
        split_idx = int(len(df) * 0.8)
        X_train, X_test = X.iloc[:split_idx], X.iloc[split_idx:]
        y_cls_train, y_cls_test = y_cls.iloc[:split_idx], y_cls.iloc[split_idx:]
        y_reg_train, y_reg_test = y_reg.iloc[:split_idx], y_reg.iloc[split_idx:]

        n_classes = int(y_cls.nunique())
        print(f"\n================ {name.upper()} (rows={len(df):,}, train={len(X_train):,}, test={len(X_test):,}) ================")

        # Classification
        for model_name, clf in get_classifiers(n_classes=n_classes).items():
            clf.fit(X_train, y_cls_train)
            preds = clf.predict(X_test)

            acc = accuracy_score(y_cls_test, preds)
            prec = precision_score(y_cls_test, preds, average="weighted", zero_division=0)
            rec = recall_score(y_cls_test, preds, average="weighted", zero_division=0)
            f1 = f1_score(y_cls_test, preds, average="weighted", zero_division=0)
            cm = confusion_matrix(y_cls_test, preds)

            print(f"[CLF] {model_name:22s} | Acc={acc:.4f} Prec={prec:.4f} Rec={rec:.4f} F1={f1:.4f}")
            clf_rows.append({
                "disaster": name,
                "model": model_name,
                "accuracy": round(acc, 4),
                "precision": round(prec, 4),
                "recall": round(rec, 4),
                "f1_score": round(f1, 4),
                "confusion_matrix": cm.tolist(),
            })

        # Regression
        for model_name, reg in get_regressors().items():
            reg.fit(X_train, y_reg_train)
            preds = reg.predict(X_test)

            mae = mean_absolute_error(y_reg_test, preds)
            rmse = float(np.sqrt(mean_squared_error(y_reg_test, preds)))
            r2 = r2_score(y_reg_test, preds)

            print(f"[REG] {model_name:24s} | MAE={mae:.4f} RMSE={rmse:.4f} R2={r2:.4f}")
            reg_rows.append({
                "disaster": name,
                "model": model_name,
                "mae": round(mae, 4),
                "rmse": round(rmse, 4),
                "r2": round(r2, 4),
            })

    clf_df = pd.DataFrame(clf_rows)
    reg_df = pd.DataFrame(reg_rows)

    clf_df.drop(columns=["confusion_matrix"]).to_csv(out_dir / "classification_results.csv", index=False)
    clf_df.to_json(out_dir / "classification_with_cm.json", orient="records", indent=2)
    reg_df.to_csv(out_dir / "regression_results.csv", index=False)

    print("\nSaved results to:")
    print(" - results/classification_results.csv")
    print(" - results/classification_with_cm.json")
    print(" - results/regression_results.csv")


if __name__ == "__main__":
    main()