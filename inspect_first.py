from pathlib import Path
import pandas as pd

eq_folder = Path("earthquakes")
print("Folder exists?:", eq_folder.exists())
print("Resolved path:", eq_folder.resolve())

files = [f for f in eq_folder.rglob("*") if f.is_file()]
print("All files found:", [str(f) for f in files])

if files:
    f = files[0]
    try:
        df = pd.read_csv(f)
    except Exception:
        df = pd.read_excel(f)

    print("Shape (rows, cols):", df.shape)
    print("Columns:", df.columns.tolist())
    print("\nMissing values:\n", df.isnull().sum())
    print("\nFirst 3 rows:\n", df.head(3))