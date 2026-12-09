
import pandas as pd
from pathlib import Path
from sklearn.metrics import confusion_matrix, classification_report

base = Path("data/processed")

human = pd.read_csv(base / "phase17_benign_auto.csv")
flipper = pd.read_csv(base / "phase19_attack_lab.csv")

human["label"] = 0
flipper["label"] = 1

data = pd.concat([human, flipper], ignore_index=True)

# Exploratory rule: unusually short key-hold duration.
data["prediction"] = (
    data["median_dwell_ms"] < 20
).astype(int)

print("=== PHASE 21: RULE-BASED BASELINE ===")

print("Human windows:", len(human))
print("HID-emulation windows:", len(flipper))

print("\nConfusion matrix:")
print(confusion_matrix(
    data["label"],
    data["prediction"],
    labels=[0, 1]
))

print("\nClassification report:")
print(classification_report(
    data["label"],
    data["prediction"],
    labels=[0, 1],
    target_names=["Human", "HID emulation"],
    zero_division=0
))

print("\nPer-scenario detection:")
scenario_col = next(
    (
        col for col in [
            "scenario",
            "condition",
            "attack_scenario"
        ]
        if col in flipper.columns
    ),
    None
)

if scenario_col:
    for scenario, group in flipper.groupby(scenario_col):
        detected = (
            group["median_dwell_ms"] < 20
        ).mean() * 100
        print(
            f"{scenario}: {detected:.1f}% "
            f"({len(group)} windows)"
        )

print("\nWARNING:")
print("Exploratory evaluation on previously inspected data.")
print("Do not report as independent model validation.")
