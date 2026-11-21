import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import confusion_matrix, classification_report

human = pd.read_csv("data/processed/human_features.csv")
machine = pd.read_csv("data/processed/machine_features.csv")

human["label"] = 0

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

# Separate human participants
splitter = GroupShuffleSplit(
    n_splits=1,
    test_size=0.20,
    random_state=42
)

train_idx, test_idx = next(
    splitter.split(human, groups=human["participant"])
)

human_train = human.iloc[train_idx]
human_test = human.iloc[test_idx]

# Training contains NO randomized-delay examples.
machine_train = machine[
    machine["scenario"].isin(["fast", "constant_delay"])
]

# Every randomized-delay example is reserved for testing.
machine_test = machine[
    machine["scenario"] == "randomized_delay"
]

train = pd.concat(
    [human_train, machine_train],
    ignore_index=True
)

test = pd.concat(
    [human_test, machine_test],
    ignore_index=True
)

model = RandomForestClassifier(
    n_estimators=200,
    class_weight="balanced",
    random_state=42,
    n_jobs=-1
)

model.fit(train[features], train["label"])

predictions = model.predict(test[features])

print("=== UNSEEN ATTACK EXPERIMENT ===")
print("Training windows:", len(train))
print("Testing windows:", len(test))

print("\nConfusion matrix:")
print(confusion_matrix(test["label"], predictions))

print("\nClassification report:")
print(classification_report(
    test["label"],
    predictions,
    zero_division=0
))

# Calculate detection of randomized-delay samples.
attack_mask = (test["label"] == 1).to_numpy()
human_mask = (test["label"] == 0).to_numpy()

print("\nUnseen randomized-delay detection rate:",
      round(predictions[attack_mask].mean() * 100, 2), "%")

print("Human false-positive rate:",
      round(predictions[human_mask].mean() * 100, 2), "%")

# Probability that each test sample is machine-generated
machine_probabilities = model.predict_proba(
    test[features]
)[:, 1]

attack_probabilities = machine_probabilities[attack_mask]
human_probabilities = machine_probabilities[human_mask]

print("\n=== PROBABILITY DIAGNOSTICS ===")

print("Unseen attack probabilities:")
print(pd.Series(attack_probabilities).describe())

print("\nHuman probabilities:")
print(pd.Series(human_probabilities).describe())

print("\n=== DECISION THRESHOLD EXPERIMENT ===")

for threshold in [0.5, 0.3, 0.2, 0.1]:
    attack_detection = (
        attack_probabilities >= threshold
    ).mean() * 100

    human_false_positives = (
        human_probabilities >= threshold
    ).mean() * 100

    print(
        f"Threshold {threshold:.1f}: "
        f"Detection = {attack_detection:.2f}%, "
        f"False positives = {human_false_positives:.2f}%"
    )

print("\n=== FEATURE DISTRIBUTIONS ===")

columns = [
    "median_interval_ms",
    "std_interval_ms",
    "iqr_interval_ms",
    "mean_dwell_ms",
    "std_dwell_ms",
]

for feature in columns:
    print(f"\n{feature}")

    print(
        "Human training median:",
        human_train[feature].median()
    )

    print(
        "Machine training median:",
        machine_train[feature].median()
    )

    print(
        "Unseen attack median:",
        machine_test[feature].median()
    )