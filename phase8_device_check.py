import pandas as pd

path = "data/processed/windows_raw_input_features.csv"
df = pd.read_csv(path)

print("=== DEVICE ATTRIBUTION TEST ===")

# Show the most recent recording session
latest_session = df["session_id"].iloc[-1]
test = df[df["session_id"] == latest_session]

print("Session:", latest_session)
print("Total windows:", len(test))
print("Distinct device tokens:", test["device_id"].nunique())

print("\nWindows per device:")
print(test.groupby("device_id").size())

print("\nTiming summary per device:")
summary = test.groupby("device_id").agg(
    windows=("window_id", "count"),
    median_dwell_ms=("median_dwell_ms", "median"),
    median_interval_ms=("median_interval_ms", "median"),
    median_flight_ms=("median_flight_ms", "median")
)

print(summary.round(2).to_string())

if test["device_id"].nunique() >= 2:
    print("\nPASS: Multiple input-device tokens observed.")
else:
    print("\nOnly one input-device token observed.")
    print("Per-device attribution needs further testing.")