import pandas as pd

# Load real human typing measurements
df = pd.read_csv("data/raw/free-text.csv")

print("=== KEYRECS DATASET ===")

print("\nShape (rows, columns):")
print(df.shape)

print("\nColumn names:")
print(df.columns.tolist())

print("\nFirst five records:")
print(df.head().to_string(index=False))

print("\nNumber of participants:")
print(df["participant"].nunique())

print("\nMissing values:")
print(df.isnull().sum())

print("\nNumerical summary:")
print(df.describe().to_string())
