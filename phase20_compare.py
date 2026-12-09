
import pandas as pd
from pathlib import Path

BASE = Path("data/processed")

human = pd.read_csv(BASE / "phase17_benign_auto.csv")
attack = pd.read_csv(BASE / "phase19_attack_lab.csv")

features = [
    "median_dwell_ms",
    "std_dwell_ms",
    "median_interval_ms",
    "std_interval_ms",
    "iqr_interval_ms",
    "median_flight_ms",
    "negative_flight_fraction",
    "long_interval_fraction",
]

# Confirm both files contain the required features.
for name, df in [("human", human), ("attack", attack)]:
    missing = set(features) - set(df.columns)
    if missing:
        raise ValueError(f"{name} is missing: {missing}")

human["group"] = "human"
# Support either naming convention.
if "scenario" in attack.columns:
    attack["group"] = attack["scenario"].astype(str)

elif "condition" in attack.columns:
    attack["group"] = attack["condition"].astype(str)

elif "attack_scenario" in attack.columns:
    attack["group"] = attack["attack_scenario"].astype(str)

else:
    raise ValueError(
        "Cannot find the attack scenario column. "
        f"Available columns: {attack.columns.tolist()}"
    )

combined = pd.concat(
    [human, attack],
    ignore_index=True
)

print("=== PHASE 20: REAL HARDWARE COMPARISON ===")
print("\nSamples per group:")
print(combined["group"].value_counts())

print("\nMedian feature values by group:")
summary = (
    combined.groupby("group")[features]
    .median()
    .round(2)
)

print(summary.to_string())

print("\n=== TIMING RANGES ===")

for group, data in combined.groupby("group"):
    print(f"\n{group}")
    print(
        data[
            ["median_interval_ms", "median_dwell_ms"]
        ].agg(["min", "median", "max"]).round(2)
    )

print("\n=== DATA QUALITY ===")
print(
    "Missing feature values:",
    combined[features].isna().sum().sum()
)
print(
    "Infinite feature values:",
    (~combined[features].apply(
        lambda col: col.map(
            lambda value: pd.notna(value)
            and abs(value) != float("inf")
        )
    )).sum().sum()
)

print("\nNo classifier trained.")
print("These are descriptive results only.")
