
import pandas as pd
from pathlib import Path

# 1. Load data
df = pd.read_csv(
    "data/raw/free-text.csv",
    low_memory=False
)

print("Original rows:", len(df))

# 2. Remove unwanted extra column
df = df.drop(columns=["Unnamed: 9"], errors="ignore")

# 3. Fix whitespace in column names
df.columns = df.columns.str.strip()

# 4. Define timing columns
timing_columns = [
    "DU.key1.key1",
    "DD.key1.key2",
    "DU.key1.key2",
    "UD.key1.key2",
    "UU.key1.key2"
]

# 5. Convert timing measurements to numbers
for col in timing_columns:
    df[col] = pd.to_numeric(df[col], errors="coerce")

print("\nMissing timing values:")
print(df[timing_columns].isna().sum())

# 6. Remove records with incomplete timing data
clean = df.dropna(subset=timing_columns).copy()

# 7. Remove physically impossible first-key dwell times
clean = clean[clean["DU.key1.key1"] > 0].copy()

# 8. Convert seconds to milliseconds
for col in timing_columns:
    clean[col] = clean[col] * 1000

# 9. Save the cleaned intermediate dataset
Path("data/processed").mkdir(parents=True, exist_ok=True)

clean.to_csv(
    "data/processed/keystrokes_numeric.csv",
    index=False
)

print("\n=== CLEANING RESULTS ===")
print("Original rows:", len(df))
print("Remaining rows:", len(clean))
print("Removed rows:", len(df) - len(clean))

print("\nTiming summary in milliseconds:")
print(clean[timing_columns].describe().to_string())

print("\nSaved to data/processed/keystrokes_numeric.csv")
