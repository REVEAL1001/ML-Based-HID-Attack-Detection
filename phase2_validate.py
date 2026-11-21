import numpy as np
import pandas as pd

df = pd.read_csv(
    "data/processed/keystrokes_numeric.csv",
    low_memory=False
)

dwell = df["DU.key1.key1"]
keydown_interval = df["DD.key1.key2"]
flight = df["UD.key1.key2"]

# Expected: DD = dwell + flight
error = (
    keydown_interval - (dwell + flight)
).abs()

# Allow 2 ms for rounding
invalid = error > 2

print("=== TIMING VALIDATION ===")
print("Total records:", len(df))
print("Consistent records:", (~invalid).sum())
print("Inconsistent records:", invalid.sum())
print("Inconsistency rate:",
      round(invalid.mean() * 100, 3), "%")

print("\nMaximum timing difference:", error.max(), "ms")

print("\nNegative flight measurements:",
      (flight < 0).sum())

print("\nIntervals exceeding 5 seconds:",
      (keydown_interval.abs() > 5000).sum())

print("\nMost inconsistent records:")
print(df.loc[
    error.nlargest(5).index,
    ["participant", "session",
     "DU.key1.key1", "DD.key1.key2",
     "UD.key1.key2"]
].to_string(index=False))
