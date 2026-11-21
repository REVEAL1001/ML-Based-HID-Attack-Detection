
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

# Load previously engineered features
df = pd.read_csv("data/processed/human_features.csv")

output = Path("results/phase2")
output.mkdir(parents=True, exist_ok=True)

# Graph 1: Typical inter-key intervals
plt.figure(figsize=(9, 5))

# Exclude extreme values only from this graph,
# not from the saved dataset.
intervals = df["median_interval_ms"]
intervals = intervals[intervals.between(0, 1000)]

plt.hist(intervals, bins=50, edgecolor="black")
plt.xlabel("Median inter-key interval (ms)")
plt.ylabel("Number of windows")
plt.title("Human Typing: Inter-Key Interval Distribution")
plt.tight_layout()
plt.savefig(output / "interval_distribution.png", dpi=150)
plt.close()

# Graph 2: Typical dwell times
plt.figure(figsize=(9, 5))

dwell = df["median_dwell_ms"]
dwell = dwell[dwell.between(0, 500)]

plt.hist(dwell, bins=50, edgecolor="black")
plt.xlabel("Median dwell time (ms)")
plt.ylabel("Number of windows")
plt.title("Human Typing: Key Hold Duration")
plt.tight_layout()
plt.savefig(output / "dwell_distribution.png", dpi=150)
plt.close()

# Graph 3: Variation within individual windows
plt.figure(figsize=(9, 5))

sample = df[
    df["median_interval_ms"].between(0, 1000)
    & df["std_interval_ms"].between(0, 2000)
]

plt.scatter(
    sample["median_interval_ms"],
    sample["std_interval_ms"],
    alpha=0.15,
    s=8
)

plt.xlabel("Median inter-key interval (ms)")
plt.ylabel("Interval standard deviation (ms)")
plt.title("Human Typing: Speed vs Variability")
plt.tight_layout()
plt.savefig(output / "typing_variability.png", dpi=150)
plt.close()

# Summarize potential outlier windows
print("\n=== HUMAN TYPING ANALYSIS ===")
print("Total windows:", len(df))
print("Participants:", df["participant"].nunique())

print("\nMedian of window median intervals:",
      df["median_interval_ms"].median(), "ms")

print("Median of window median dwell times:",
      df["median_dwell_ms"].median(), "ms")

extreme = (df["long_interval_fraction"] > 0).sum()

print("\nWindows containing long intervals:", extreme)
print("Percentage:", round(100 * extreme / len(df), 2), "%")

print("\nGraphs saved to:", output)
