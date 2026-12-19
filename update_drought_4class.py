from pathlib import Path
import numpy as np
import pandas as pd

path = Path("processed_data/drought_clean.csv")
df = pd.read_csv(path)
s = df["target_reg_spei3"]

# 0 = Normal / No Drought (SPEI3 > -0.5)
# 1 = Mild / Moderate Drought (-1.5 <= SPEI3 <= -0.5)
# 2 = Severe Drought (-2.0 <= SPEI3 < -1.5)
# 3 = Extreme Drought (SPEI3 < -2.0)
df["target_class_drought"] = np.where(
    s < -2.0, 3,
    np.where(s < -1.5, 2,
    np.where(s <= -0.5, 1, 0))
).astype(int)

df.to_csv(path, index=False)
print("Updated drought_clean.csv shape:", df.shape)
print("Nulls:", int(df.isnull().sum().sum()))
print("4-class counts (0=Normal, 1=Mild/Moderate, 2=Severe, 3=Extreme):")
print(df["target_class_drought"].value_counts().sort_index())