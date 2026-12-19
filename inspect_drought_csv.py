from pathlib import Path
import pandas as pd

# dragout ya root folder mein nayi csv files check karte hain
csv_files = [f for f in Path("dragout").rglob("*.csv")] + [
    f for f in Path(".").glob("*drought*.csv")
] + [
    f for f in Path(".").glob("*dragout*.csv")
]
csv_files = sorted(set(csv_files), key=lambda p: p.stat().st_mtime, reverse=True)

print("Found CSV files:", [str(f) for f in csv_files])

if csv_files:
    f = csv_files[0]
    print(f"\n--- Inspecting: {f} ---")
    # Pehle 100,000 rows check karte hain taake memory safe rahe
    df = pd.read_csv(f, nrows=100_000)
    print("Preview shape (up to 100k rows):", df.shape)
    print("Columns:", df.columns.tolist())
    print("\nMissing values (in preview):\n", df.isnull().sum())
    print("\nFirst 5 rows:\n", df.head(5))