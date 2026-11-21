from pathlib import Path

import numpy as np
import pandas as pd

rng = np.random.default_rng(42)

WINDOW_SIZE = 30
RUNS_PER_SCENARIO = 200
WINDOWS_PER_RUN = 3

output = Path("data/processed")
output.mkdir(parents=True, exist_ok=True)

rows = []

scenarios = [
    "fast",
    "constant_delay",
    "randomized_delay",
]

for scenario in scenarios:
    for run in range(RUNS_PER_SCENARIO):

        # One run can produce several consecutive windows.
        # These settings vary across independent runs.
        if scenario == "fast":
            center = rng.uniform(5, 30)
            jitter = rng.uniform(1, 5)

        elif scenario == "constant_delay":
            center = rng.uniform(100, 200)
            jitter = rng.uniform(1, 8)

        else:
            center = rng.uniform(100, 280)
            jitter = rng.uniform(20, 100)

        run_id = f"{scenario}_{run:04d}"

        for window_id in range(WINDOWS_PER_RUN):

            # Generate keydown-to-keydown intervals.
            intervals = rng.normal(
                center, jitter, WINDOW_SIZE
            ).clip(1)

            # Add occasional pauses to randomized timing.
            if scenario == "randomized_delay":
                pause_mask = (
                    rng.random(WINDOW_SIZE) < 0.08
                )
                intervals[pause_mask] += rng.uniform(
                    300, 1500, pause_mask.sum()
                )

            # Generate key-hold durations.
            if scenario == "fast":
                dwell = rng.normal(
                    12, 3, WINDOW_SIZE
                ).clip(1)
            elif scenario == "constant_delay":
                dwell = rng.normal(
                    55, 6, WINDOW_SIZE
                ).clip(1)
            else:
                dwell = rng.normal(
                    90, 25, WINDOW_SIZE
                ).clip(1)

            # Ensure mathematical timing consistency:
            # DD = dwell + flight
            flight = intervals - dwell

            # Extract the same features as Phase 2.
            features = {
                "run_id": run_id,
                "scenario": scenario,
                "window_id": window_id,
                "label": 1,

                "mean_dwell_ms": dwell.mean(),
                "median_dwell_ms": np.median(dwell),
                "std_dwell_ms": dwell.std(ddof=1),

                "mean_interval_ms": intervals.mean(),
                "median_interval_ms": np.median(intervals),
                "std_interval_ms": intervals.std(ddof=1),

                "iqr_interval_ms": (
                    np.percentile(intervals, 75)
                    - np.percentile(intervals, 25)
                ),

                "mean_flight_ms": flight.mean(),
                "median_flight_ms": np.median(flight),

                "negative_flight_fraction": (
                    flight < 0
                ).mean(),

                "long_interval_fraction": (
                    np.abs(intervals) > 5000
                ).mean(),
            }

            rows.append(features)

df = pd.DataFrame(rows)

df.to_csv(
    output / "machine_features.csv",
    index=False
)

print("=== MACHINE DATA GENERATION ===")
print("Total windows:", len(df))
print("Independent simulation runs:",
      df["run_id"].nunique())

print("\nWindows by scenario:")
print(df["scenario"].value_counts())

print("\nMissing values:")
print(df.isna().sum().sum())

print("\nFirst five feature vectors:")
print(df.head().to_string(index=False))

print("\nSaved to:", output / "machine_features.csv")
