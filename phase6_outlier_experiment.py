import numpy as np
import pandas as pd

from sklearn.ensemble import IsolationForest
from sklearn.model_selection import GroupShuffleSplit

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

# Reproduce your existing participant-aware split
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

# Verify participant separation
assert set(human_train.participant).isdisjoint(
    set(human_val.participant)
)
assert set(human_train.participant).isdisjoint(
    set(human_test.participant)
)
assert set(human_val.participant).isdisjoint(
    set(human_test.participant)
)

def experiment(name, cap_outliers=False):

    X_train = human_train[features].copy()
    X_val = human_val[features].copy()
    X_test = human_test[features].copy()
    X_machine = machine[features].copy()

    if cap_outliers:
        # Learn caps from training data only
        lower = X_train.quantile(0.01)
        upper = X_train.quantile(0.99)

        X_train = X_train.clip(
            lower=lower, upper=upper, axis=1
        )
        X_val = X_val.clip(
            lower=lower, upper=upper, axis=1
        )
        X_test = X_test.clip(
            lower=lower, upper=upper, axis=1
        )
        X_machine = X_machine.clip(
            lower=lower, upper=upper, axis=1
        )

    model = IsolationForest(
        n_estimators=200,
        contamination="auto",
        random_state=42,
        n_jobs=-1
    )

    model.fit(X_train)

    # Determine threshold from human validation only
    val_scores = -model.score_samples(X_val)
    threshold = np.quantile(val_scores, 0.98)

    human_scores = -model.score_samples(X_test)
    machine_scores = -model.score_samples(X_machine)

    human_flags = human_scores > threshold
    machine_flags = machine_scores > threshold

    print(f"\n=== {name} ===")
    print("Threshold:", round(threshold, 4))
    print(
        "Human false-positive rate:",
        round(human_flags.mean() * 100, 2), "%"
    )

    for scenario in sorted(machine.scenario.unique()):
        mask = (machine.scenario == scenario).to_numpy()

        rate = machine_flags[mask].mean() * 100

        print(
            scenario,
            "detection:",
            round(rate, 2), "%"
        )

    print(
        "Median human anomaly score:",
        round(np.median(human_scores), 4)
    )
    print(
        "Median machine anomaly score:",
        round(np.median(machine_scores), 4)
    )

experiment("MODEL A: ORIGINAL DATA")
experiment("MODEL B: CAPPED EXTREME VALUES", True)