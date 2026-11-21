import pandas as pd

from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import GroupShuffleSplit

human = pd.read_csv("data/processed/human_features.csv")
machine = pd.read_csv("data/processed/machine_features.csv")

human["label"] = 0

features = [
    "mean_dwell_ms", "median_dwell_ms",
    "std_dwell_ms", "mean_interval_ms",
    "median_interval_ms", "std_interval_ms",
    "iqr_interval_ms", "mean_flight_ms",
    "median_flight_ms", "negative_flight_fraction",
    "long_interval_fraction",
]

# Split human participants, not individual windows.
splitter = GroupShuffleSplit(
    n_splits=1,
    test_size=0.2,
    random_state=42
)

train_idx, test_idx = next(
    splitter.split(human, groups=human["participant"])
)

human_train = human.iloc[train_idx]
human_test = human.iloc[test_idx]

scenarios = [
    "fast",
    "constant_delay",
    "randomized_delay"
]

results = []

for unseen in scenarios:

    # Completely exclude the target scenario
    # from the training dataset.
    machine_train = machine[
        machine["scenario"] != unseen
    ]

    machine_test = machine[
        machine["scenario"] == unseen
    ]

    train = pd.concat(
        [human_train, machine_train],
        ignore_index=True
    )

    model = RandomForestClassifier(
        n_estimators=200,
        class_weight="balanced",
        random_state=42,
        n_jobs=-1
    )

    model.fit(train[features], train["label"])

    # Evaluate the previously unseen scenario.
    attack_predictions = model.predict(
        machine_test[features]
    )

    # Evaluate held-out human participants.
    human_predictions = model.predict(
        human_test[features]
    )

    results.append({
        "unseen_scenario": unseen,
        "attack_detection_percent":
            attack_predictions.mean() * 100,
        "human_false_positive_percent":
            human_predictions.mean() * 100,
        "attack_windows": len(machine_test),
        "human_windows": len(human_test)
    })

results_df = pd.DataFrame(results)

print("\n=== UNSEEN SCENARIO COMPARISON ===")
print(results_df.to_string(index=False))

results_df.to_csv(
    "data/processed/scenario_comparison.csv",
    index=False
)

print("\nResults saved successfully.")