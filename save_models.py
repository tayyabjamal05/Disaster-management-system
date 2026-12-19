from pathlib import Path
import joblib
import pandas as pd
from train_models import DATASETS, get_classifiers, get_regressors


def main():
    models_dir = Path("models")
    models_dir.mkdir(exist_ok=True)

    for name, (csv_path, cls_col, reg_col) in DATASETS.items():
        fpath = Path(csv_path)
        if not fpath.exists():
            continue

        df = pd.read_csv(fpath)
        feature_cols = [c for c in df.columns if c not in {cls_col, reg_col}]
        X = df[feature_cols].apply(pd.to_numeric, errors="coerce").fillna(0.0)
        y_cls = df[cls_col].astype(int)
        y_reg = pd.to_numeric(df[reg_col], errors="coerce").fillna(0.0)

        split_idx = int(len(df) * 0.8)
        X_train = X.iloc[:split_idx]
        y_cls_train = y_cls.iloc[:split_idx]
        y_reg_train = y_reg.iloc[:split_idx]

        n_classes = int(y_cls.nunique())

        clfs = get_classifiers(n_classes=n_classes)
        regs = get_regressors()

        fitted_clfs = {}
        for m_name, model in clfs.items():
            model.fit(X_train, y_cls_train)
            fitted_clfs[m_name] = model

        fitted_regs = {}
        for m_name, model in regs.items():
            model.fit(X_train, y_reg_train)
            fitted_regs[m_name] = model

        defaults = {col: round(float(X_train[col].median()), 4) for col in feature_cols}

        bundle = {
            "disaster": name,
            "features": feature_cols,
            "defaults": defaults,
            "classifiers": fitted_clfs,
            "regressors": fitted_regs,
        }
        joblib.dump(bundle, models_dir / f"{name}_bundle.joblib")
        print(f"Saved {name}_bundle.joblib ({len(feature_cols)} features)")


if __name__ == "__main__":
    main()