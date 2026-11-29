
import pandas as pd
import numpy as np

path = "data/processed/windows_raw_input_features.csv"

df = pd.read_csv(path)

features = [
    "mean_dwell_ms",
    "median_dwell_ms",
    "std_dwell_ms",
    "mean_interval_ms",
    "median_interval_ms",
    "std_interval_ms",
    "iqr_interval_ms",
    "mean_flight_ms",
    "median_flight_ms",
    "negative_flight_fraction",
    "long_interval_fraction",
]

print("=== WINDOWS RAW INPUT VALIDATION ===")

print("Total windows:", len(df))
print("Recording sessions:", df["session_id"].nunique())
print("Missing feature values:", df[features].isna().sum().sum())

print("\nKey pairs per window:")
print(df["key_pairs"].value_counts())

print("\nMedian interval across windows:",
      round(df["median_interval_ms"].median(), 2), "ms")

print("Median dwell across windows:",
      round(df["median_dwell_ms"].median(), 2), "ms")

print("\nWindows per recording session:")
print(df.groupby("session_id").size())

# Check basic feature validity
checks = {
    "All features finite":
        np.isfinite(df[features].to_numpy()).all(),

    "All windows contain 30 pairs":
        (df["key_pairs"] == 30).all(),

    "Positive median dwell":
        (df["median_dwell_ms"] > 0).all(),

    "Positive median intervals":
        (df["median_interval_ms"] > 0).all(),

    "Valid negative flight fractions":
        df["negative_flight_fraction"].between(0, 1).all(),

    "Valid long interval fractions":
        df["long_interval_fraction"].between(0, 1).all(),

    "Mean timing relationship holds":
        np.allclose(
            df["mean_interval_ms"],
            df["mean_dwell_ms"] + df["mean_flight_ms"],
            atol=0.01
        ),
}

print("\n=== VALIDATION CHECKS ===")

for name, passed in checks.items():
    print(f"{name}: {'PASS' if passed else 'FAIL'}")

print("\n=== FEATURE SUMMARY ===")
print(df[features].describe().round(2).to_string())
