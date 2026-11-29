import pandas as pd

events = pd.read_csv("data/device_events.csv")
windows = pd.read_csv(
    "data/processed/windows_raw_input_features.csv"
)

events["timestamp_utc"] = pd.to_datetime(
    events["timestamp_utc"], utc=True
)
windows["timestamp_utc"] = pd.to_datetime(
    windows["timestamp_utc"], utc=True
)

# Analyze only the latest typing recording session.
latest_session = windows["session_id"].iloc[-1]
windows = windows[
    windows["session_id"] == latest_session
].copy()

session_start = windows["timestamp_utc"].min()
session_end = windows["timestamp_utc"].max()

# Include nearby device events with a time buffer.
nearby = events[
    events["timestamp_utc"].between(
        session_start - pd.Timedelta(minutes=2),
        session_end + pd.Timedelta(minutes=2)
    )
].copy()

additions = nearby[
    nearby["event_type"] == "ADDED"
].sort_values("timestamp_utc")

print("=== PHASE 9: TEMPORAL CORRELATION ===")
print("Typing session:", latest_session)
print("Feature windows:", len(windows))
print("Nearby device-addition entries:", len(additions))

results = []

for _, window in windows.iterrows():
    earlier = additions[
        additions["timestamp_utc"]
        <= window["timestamp_utc"]
    ]

    if earlier.empty:
        seconds = None
    else:
        # Time since latest observed keyboard-class addition.
        seconds = (
            window["timestamp_utc"]
            - earlier["timestamp_utc"].max()
        ).total_seconds()

    results.append({
        "device_id": window["device_id"],
        "window_id": window["window_id"],
        "window_end_utc": window["timestamp_utc"],
        "seconds_since_latest_addition": seconds,
        "median_interval_ms": window["median_interval_ms"]
    })

result = pd.DataFrame(results)

print("\n=== CORRELATION RESULTS ===")
print(result.to_string(index=False))

result.to_csv(
    "data/processed/phase9_temporal_correlation.csv",
    index=False
)

print("\nSaved temporal correlation results.")
print("NOTE: This does not prove physical device identity.")