import pandas as pd

from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    confusion_matrix,
    classification_report,
)

# STEP 1: Load both datasets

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

# STEP 2: Split human data by participant

splitter = GroupShuffleSplit(
    n_splits=1,
    test_size=0.20,
    random_state=42,
)

h_train_idx, h_test_idx = next(
    splitter.split(human, groups=human["participant"])
)

human_train = human.iloc[h_train_idx].copy()
human_test = human.iloc[h_test_idx].copy()

# STEP 3: Split machine data by simulation run
# Keep each scenario represented in both sets.

machine_train_parts = []
machine_test_parts = []

for scenario, subset in machine.groupby("scenario"):

    m_train_idx, m_test_idx = next(
        splitter.split(subset, groups=subset["run_id"])
    )

    machine_train_parts.append(subset.iloc[m_train_idx])
    machine_test_parts.append(subset.iloc[m_test_idx])

machine_train = pd.concat(machine_train_parts)
machine_test = pd.concat(machine_test_parts)

# Verify there are no overlapping groups
assert set(human_train["participant"]).isdisjoint(
    set(human_test["participant"])
)

assert set(machine_train["run_id"]).isdisjoint(
    set(machine_test["run_id"])
)

# STEP 4: Prepare the training and testing tables

train = pd.concat(
    [human_train, machine_train],
    ignore_index=True
)

test = pd.concat(
    [human_test, machine_test],
    ignore_index=True
)

X_train = train[features]
y_train = train["label"]

X_test = test[features]
y_test = test["label"]

# STEP 5: Train Random Forest

model = RandomForestClassifier(
    n_estimators=200,
    class_weight="balanced",
    random_state=42,
    n_jobs=-1,
)

model.fit(X_train, y_train)

ml_predictions = model.predict(X_test)

# STEP 6: Build fixed-rule baseline
# These are illustrative thresholds, not optimized rules.

def rule_detector(data):
    suspicious = (
        (data["median_interval_ms"] < 80)
        | (data["std_dwell_ms"] < 12)
    )
    return suspicious.astype(int)

rule_predictions = rule_detector(X_test)

# STEP 7: Compare results

def evaluate(name, truth, predictions):

    print(f"\n=== {name} ===")

    print("Accuracy:",
          round(accuracy_score(truth, predictions), 4))

    print("Precision:",
          round(precision_score(
              truth, predictions, zero_division=0
          ), 4))

    print("Recall:",
          round(recall_score(
              truth, predictions, zero_division=0
          ), 4))

    print("F1:",
          round(f1_score(
              truth, predictions, zero_division=0
          ), 4))

    print("\nConfusion matrix:")
    print(confusion_matrix(truth, predictions))

    print("\nClassification report:")
    print(classification_report(
        truth, predictions, zero_division=0
    ))

evaluate("RULE-BASED DETECTOR", y_test, rule_predictions)

evaluate("RANDOM FOREST", y_test, ml_predictions)

# STEP 8: Evaluate each machine scenario

print("\n=== DETECTION BY SCENARIO ===")

machine_mask = test["label"] == 1

for scenario in sorted(machine["scenario"].unique()):

    mask = machine_mask & (test["scenario"] == scenario)

    print(f"\nScenario: {scenario}")
    print("Samples:", mask.sum())
    print(
        "Rule detection rate:",
        round(rule_predictions[mask.to_numpy()].mean(), 4)
    )
    print(
        "ML detection rate:",
        round(ml_predictions[mask.to_numpy()].mean(), 4)
    )

# STEP 9: Human false-positive rates

human_mask = (test["label"] == 0).to_numpy()

print("\n=== HUMAN FALSE POSITIVES ===")
print("Rule false-positive rate:",
      round(rule_predictions[human_mask].mean(), 4))

print("ML false-positive rate:",
      round(ml_predictions[human_mask].mean(), 4))

# STEP 10: Feature importance

importance = pd.Series(
    model.feature_importances_,
    index=features,
).sort_values(ascending=False)

print("\n=== FEATURE IMPORTANCE ===")
print(importance.to_string())

print("\nTraining samples:", len(train))
print("Testing samples:", len(test))

print("Train participants:",
      human_train["participant"].nunique())

print("Test participants:",
      human_test["participant"].nunique())

print("Train simulation runs:",
      machine_train["run_id"].nunique())

print("Test simulation runs:",
      machine_test["run_id"].nunique())
