import pandas as pd

path = "data/processed/phase14_device_join.csv"

df = pd.read_csv(path)

print("=== PHASE 15: INTEGRATION VALIDATION ===")

print("Total windows:", len(df))
print("Input sources:", df["device_id"].nunique())

print("\nMapping status:")
print(df["mapping_status"].value_counts())

print("\nEvent relationships:")
print(df["relation"].value_counts())

duplicates = df.duplicated(
    subset=["device_id", "window_id"]
).sum()

print("\nDuplicate device/window pairs:", duplicates)

matched = df["mapping_status"].eq("MATCHED")

print(
    "Mapping coverage:",
    round(matched.mean() * 100, 2), "%"
)

arrival = df["relation"].str.startswith(
    "MATCHED_ADDITION", na=False
)

print(
    "Windows with matched arrivals:",
    int(arrival.sum())
)

print("\n=== PER-DEVICE SUMMARY ===")

summary = df.groupby("device_id").agg(
    windows=("window_id", "count"),
    mapped=("mapping_status",
            lambda x: (x == "MATCHED").sum()),
    arrival_windows=("relation",
                     lambda x: x.str.startswith(
                         "MATCHED_ADDITION"
                     ).sum())
)

print(summary.to_string())

assert duplicates == 0, "Duplicate window records found"
assert len(df) > 0, "No integration records found"

print("\nBasic integration checks passed.")
