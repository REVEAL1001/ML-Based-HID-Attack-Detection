import pandas as pd

df = pd.read_csv("data/device_events.csv")

print("=== DEVICE EVENT VERIFICATION ===")
print("Total recorded events:", len(df))

print("\nEvents by type:")
print(df["event_type"].value_counts())

print("\nUnique device hashes:")
print(df["device_hash"].nunique())

print("\nDevice event history:")
print(df[
    ["timestamp_utc", "event_type",
     "device_hash", "friendly_name"]
].to_string(index=False))

# Count additions and removals per device entry.
summary = pd.crosstab(
    df["device_hash"],
    df["event_type"]
)

summary = summary.reindex(
    columns=["ADDED", "REMOVED"],
    fill_value=0
)

summary["balanced"] = (
    summary["ADDED"] == summary["REMOVED"]
)

print("\n=== CONNECTION / DISCONNECTION CHECK ===")
print(summary.to_string())

print("\nAll entries balanced:",
      bool(summary["balanced"].all()))
