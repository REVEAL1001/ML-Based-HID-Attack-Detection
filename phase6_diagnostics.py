import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import (
    confusion_matrix,
    classification_report
)

# Load existing feature datasets
human = pd.read_csv("data/processed/human_features.csv")
machine = pd.read_csv("data/processed/machine_features.csv")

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
    "long_interval_fraction"
]

# Split by participant, preventing group leakage
splitter = GroupShuffleSplit(
    n_splits=1,
    test_size=0.20,
    random_state=42
)

train_idx, remaining_idx = next(
    splitter.split(human, groups=human["participant"])
)

human_train = human.iloc[train_idx]
human_remaining = human.iloc[remaining_idx]

# Split remaining humans into validation and test sets
val_idx, test_idx = next(
    GroupShuffleSplit(
        n_splits=1,
        test_size=0.50,
        random_state=43
    ).split(
        human_remaining,
        groups=human_remaining["participant"]
    )
)

human_val = human_remaining.iloc[val_idx]
human_test = human_remaining.iloc[test_idx]

# Train only on human typing
model = IsolationForest(
    n_estimators=200,
    contamination="auto",
    random_state=42,
    n_jobs=-1
)

model.fit(human_train[features])

# Higher value means more anomalous
val_scores = -model.score_samples(human_val[features])

# Choose threshold targeting ~2% false positives
# using held-out human validation data only
threshold = pd.Series(val_scores).quantile(0.98)

print("Anomaly threshold:", threshold)

# Evaluate on untouched human test participants
human_scores = -model.score_samples(human_test[features])

human_predictions = (human_scores > threshold).astype(int)

# Evaluate on simulated machine scenarios
machine_scores = -model.score_samples(machine[features])

machine_predictions = (machine_scores > threshold).astype(int)

print("\n=== HUMAN FALSE POSITIVE RATE ===")
print(round(human_predictions.mean() * 100, 2), "%")

print("\n=== MACHINE DETECTION BY SCENARIO ===")

for scenario in machine["scenario"].unique():

    mask = (machine["scenario"] == scenario).to_numpy()

    detection_rate = machine_predictions[mask].mean() * 100

    print(
        scenario,
        ":",
        round(detection_rate, 2),
        "%"
    )

# Overall confusion matrix
y_true = [0] * len(human_test) + [1] * len(machine)
y_pred = list(human_predictions) + list(machine_predictions)

print("\n=== CONFUSION MATRIX ===")
print(confusion_matrix(y_true, y_pred))

print("\n=== CLASSIFICATION REPORT ===")
print(classification_report(
    y_true,
    y_pred,
    zero_division=0
))

print("\nTraining human windows:", len(human_train))
print("Validation human windows:", len(human_val))
print("Testing human windows:", len(human_test))
print("Machine windows:", len(machine))

print("\n=== ANOMALY SCORE DIAGNOSTICS ===")

for scenario in machine["scenario"].unique():

    subset = machine[
        machine["scenario"] == scenario
    ]

    scores = -model.score_samples(subset[features])

    print(f"\n{scenario}")
    print("Minimum score:", scores.min())
    print("Median score:", np.median(scores))
    print("Maximum score:", scores.max())

human_test_scores = -model.score_samples(
    human_test[features]
)

print("\nHuman test scores:")
print("Minimum:", human_test_scores.min())
print("Median:", np.median(human_test_scores))
print("Maximum:", human_test_scores.max())

print("\nCurrent threshold:", threshold)

print("\n=== HUMAN TRAINING OUTLIERS ===")

for feature in [
    "mean_interval_ms",
    "std_interval_ms",
    "mean_dwell_ms",
    "std_dwell_ms"
]:
    print(f"\n{feature}")
    print(
        human_train[feature].quantile(
            [0.50, 0.90, 0.99, 0.999]
        )
    )
    print("Maximum:", human_train[feature].max())
