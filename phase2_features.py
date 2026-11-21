
from pathlib import Path

import numpy as np
import pandas as pd

INPUT = Path("data/raw/free-text.csv")
OUTPUT = Path("data/processed/human_features.csv")

WINDOW_SIZE = 30

# Step 1: Load original data and remember row positions.
df = pd.read_csv(INPUT, low_memory=False)
df.columns = df.columns.str.strip()
df["source_row"] = np.arange(len(df))

timing_cols = [
    "DU.key1.key1",
    "DD.key1.key2",
    "DU.key1.key2",
    "UD.key1.key2",
    "UU.key1.key2",
]

# Step 2: Convert timing columns to numbers.
for col in timing_cols:
    df[col] = pd.to_numeric(df[col], errors="coerce")

# Step 3: Remove incomplete and invalid dwell records.
df = df.dropna(
    subset=["participant", "session"] + timing_cols
).copy()

df = df[df["DU.key1.key1"] > 0].copy()

# Step 4: Convert seconds into milliseconds.
for col in timing_cols:
    df[col] *= 1000

# Step 5: Keep records in their original order.
df = df.sort_values("source_row").copy()

# A new segment starts at any participant/session change
# or whenever a removed row creates a gap.
new_segment = (
    df["participant"].ne(df["participant"].shift())
    | df["session"].ne(df["session"].shift())
    | df["source_row"].diff().ne(1)
)

df["segment_id"] = new_segment.cumsum()

# Step 6: Create feature vectors from 30-row windows.
feature_rows = []

for segment_id, segment in df.groupby("segment_id"):
    participant = segment["participant"].iloc[0]
    session = segment["session"].iloc[0]

    # Only use complete windows.
    for start in range(0, len(segment) - WINDOW_SIZE + 1,
                       WINDOW_SIZE):

        window = segment.iloc[start:start + WINDOW_SIZE]

        dwell = window["DU.key1.key1"]
        interval = window["DD.key1.key2"]
        flight = window["UD.key1.key2"]

        features = {
            "participant": participant,
            "session": session,
            "segment_id": segment_id,
            "start_row": int(window["source_row"].iloc[0]),

            # Dwell-time features
            "mean_dwell_ms": dwell.mean(),
            "median_dwell_ms": dwell.median(),
            "std_dwell_ms": dwell.std(),

            # Inter-key interval features
            "mean_interval_ms": interval.mean(),
            "median_interval_ms": interval.median(),
            "std_interval_ms": interval.std(),
            "iqr_interval_ms": (
                interval.quantile(0.75)
                - interval.quantile(0.25)
            ),

            # Flight-time features
            "mean_flight_ms": flight.mean(),
            "median_flight_ms": flight.median(),
            "negative_flight_fraction": (flight < 0).mean(),

            # Extreme-time indicators for inspection
            "long_interval_fraction": (
                interval.abs() > 5000
            ).mean(),
        }

        feature_rows.append(features)

# Step 7: Create the feature table.
result = pd.DataFrame(feature_rows)

OUTPUT.parent.mkdir(parents=True, exist_ok=True)
result.to_csv(OUTPUT, index=False)

print("\n=== FEATURE ENGINEERING COMPLETE ===")
print("Windows created:", len(result))
print("Participants:", result["participant"].nunique())

print("\nFirst five feature vectors:")
print(result.head().to_string(index=False))

print("\nMissing values:")
print(result.isna().sum())

print("\nSaved to:", OUTPUT)
