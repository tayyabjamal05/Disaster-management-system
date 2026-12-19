from pathlib import Path
import pandas as pd

ls_folder = Path("landescape")
files = [f for f in ls_folder.rglob("*") if f.is_file()]
print("Files in landescape:", [str(f) for f in files])

f = files[0]
try:
    df = pd.read_csv(f)
except Exception:
    df = pd.read_excel(f)

print("Shape (rows, cols):", df.shape)
print("Columns:", df.columns.tolist())
print("\nMissing values:\n", df.isnull().sum())
print("\nFirst 3 rows:\n", df.head(3))