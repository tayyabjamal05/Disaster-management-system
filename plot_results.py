import json
from pathlib import Path
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

res_dir = Path("results")
plots_dir = res_dir / "plots"
plots_dir.mkdir(parents=True, exist_ok=True)

clf_df = pd.read_csv(res_dir / "classification_results.csv")
reg_df = pd.read_csv(res_dir / "regression_results.csv")
cm_data = json.loads((res_dir / "classification_with_cm.json").read_text(encoding="utf-8"))

for disaster in clf_df["disaster"].unique():
    print(f"\n=== {disaster.upper()} — CLASSIFICATION ===")
    print(clf_df[clf_df["disaster"] == disaster][["model", "accuracy", "precision", "recall", "f1_score"]].to_string(index=False))

    print(f"\n=== {disaster.upper()} — REGRESSION ===")
    print(reg_df[reg_df["disaster"] == disaster][["model", "mae", "rmse", "r2"]].to_string(index=False))

    # Plot F1-score comparison per disaster
    sub_clf = clf_df[clf_df["disaster"] == disaster]
    plt.figure(figsize=(8, 4))
    plt.bar(sub_clf["model"], sub_clf["f1_score"])
    plt.title(f"{disaster.capitalize()} Classification F1-Score")
    plt.ylabel("Weighted F1-Score")
    plt.xticks(rotation=20, ha="right")
    plt.tight_layout()
    plt.savefig(plots_dir / f"{disaster}_clf_f1.png", dpi=150)
    plt.close()

    # Plot Regression R2 comparison per disaster
    sub_reg = reg_df[reg_df["disaster"] == disaster]
    plt.figure(figsize=(8, 4))
    plt.bar(sub_reg["model"], sub_reg["r2"])
    plt.title(f"{disaster.capitalize()} Regression R²")
    plt.ylabel("R² Score")
    plt.xticks(rotation=20, ha="right")
    plt.tight_layout()
    plt.savefig(plots_dir / f"{disaster}_reg_r2.png", dpi=150)
    plt.close()

# Save confusion matrix heatmaps
for item in cm_data:
    cm = np.array(item["confusion_matrix"])
    safe_model = item["model"].lower().replace(" ", "_")
    plt.figure(figsize=(4.5, 4))
    plt.imshow(cm, cmap="Blues")
    plt.title(f"{item['disaster'].capitalize()} - {item['model']}")
    plt.xlabel("Predicted")
    plt.ylabel("Actual")
    plt.colorbar()
    for i in range(cm.shape[0]):
        for j in range(cm.shape[1]):
            plt.text(j, i, str(cm[i, j]), ha="center", va="center", color="black")
    plt.tight_layout()
    plt.savefig(plots_dir / f"{item['disaster']}_{safe_model}_cm.png", dpi=150)
    plt.close()

print(f"\nSaved plots to {plots_dir}")