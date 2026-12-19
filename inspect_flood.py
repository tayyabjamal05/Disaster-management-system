from pathlib import Path
import pandas as pd

fl_folder = Path("flood")
print("Folder exists?:", fl_folder.exists())
files = sorted([f for f in fl_folder.rglob("*") if f.is_file()])
print("Files in flood:", [str(f) for f in files])

if files:
    f = files[0]
    print(f"\n--- Inspecting: {f.name} ---")
    try:
        df = pd.read_csv(f, nrows=100_000)
        print("Read as CSV.")
    except Exception:
        df = pd.read_excel(f)
        print("Read as Excel.")

    print("Shape (rows, cols):", df.shape)
    print("Columns:", df.columns.tolist())
    print("\nMissing values:\n", df.isnull().sum())
    print("\nFirst 5 rows:\n", df.head(5))