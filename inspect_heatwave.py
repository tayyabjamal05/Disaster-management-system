from pathlib import Path
import pandas as pd

hw_folder = Path("hatewave")
files = sorted([f for f in hw_folder.rglob("*") if f.is_file()])
print("Files in hatewave:", [f.name for f in files])

for f in files[:2]:  # Pehli 2 files check karte hain (PKM00041530 (1) aur PKM00041530)
    print(f"\n--- Inspecting: {f.name} ---")
    try:
        df = pd.read_csv(f, nrows=5)
        print("Read as CSV. Columns:", df.columns.tolist())
    except Exception as e1:
        try:
            df = pd.read_excel(f, nrows=5)
            print("Read as Excel. Columns:", df.columns.tolist())
        except Exception as e2:
            print("Could not read directly:", e1, "|", e2)
            with open(f, "r", errors="ignore") as fp:
                for _ in range(5):
                    print("  RAW:", fp.readline().strip())
                    