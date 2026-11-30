import pandas as pd
from pathlib import Path

EVENTS = Path("data/device_events.csv")
WINDOWS = Path(
    "data/processed/windows_raw_input_features_v2.csv"
)

events = pd.read_csv(EVENTS)
windows = pd.read_csv(WINDOWS)

events["timestamp_utc"] = pd.to_datetime(
    events["timestamp_utc"], utc=True
)

for col in ["window_start_utc", "window_end_utc"]:
    windows[col] = pd.to_datetime(
        windows[col], utc=True
    )

# Select the latest recording session
session_id = windows["session_id"].iloc[-1]
windows = windows[
    windows["session_id"] == session_id
].copy()

# Only device additions near the experiment
start = windows["window_start_utc"].min()
end = windows["window_end_utc"].max()

additions = events[
    (events["event_type"] == "ADDED")
    & events["timestamp_utc"].between(
        start - pd.Timedelta(minutes=2), end
    )
].sort_values("timestamp_utc")

print("=== PHASE 11: TEMPORAL CORRELATION ===")
print("Recording session:", session_id)
print("Typing windows:", len(windows))
print("Nearby addition entries:", len(additions))

results = []

for _, window in windows.iterrows():

    # Find additions occurring before window start.
    previous = additions[
        additions["timestamp_utc"]
        <= window["window_start_utc"]
    ]

    delay = None

    if not previous.empty:
        latest = previous["timestamp_utc"].max()
        delay = (
            window["window_start_utc"] - latest
        ).total_seconds()

    results.append({
        "device_id": window["device_id"],
        "window_id": window["window_id"],
        "window_start_utc": window["window_start_utc"],
        "window_end_utc": window["window_end_utc"],
        "seconds_since_latest_addition": delay,
    })

result = pd.DataFrame(results)

print("\n", result.to_string(index=False))

output = Path(
    "data/processed/phase11_correlation.csv"
)

result.to_csv(output, index=False)

print("\nSaved:", output)
print("NOTE: Time association only.")
print("Physical-device mapping is not verified.")