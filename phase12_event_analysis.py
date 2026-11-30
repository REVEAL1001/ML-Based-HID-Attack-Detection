import pandas as pd

events = pd.read_csv("data/device_events.csv")
windows = pd.read_csv(
    "data/processed/windows_raw_input_features_v2.csv"
)

events["timestamp_utc"] = pd.to_datetime(
    events["timestamp_utc"], utc=True
)

for col in ["window_start_utc", "window_end_utc"]:
    windows[col] = pd.to_datetime(
        windows[col], utc=True
    )

# Latest recording session
session = windows["session_id"].iloc[-1]

windows = windows[
    windows["session_id"] == session
].sort_values("window_start_utc").copy()

# Limit to arrivals around this experiment
start = windows["window_start_utc"].min()
end = windows["window_end_utc"].max()

additions = events[
    (events["event_type"] == "ADDED")
    & events["timestamp_utc"].between(
        start - pd.Timedelta(minutes=2),
        end
    )
].sort_values("timestamp_utc").copy()

print("=== PHASE 12: EVENT ANALYSIS ===")
print("Session:", session)
print("Windows:", len(windows))
print("Addition entries:", len(additions))

results = []

for _, window in windows.iterrows():

    w_start = window["window_start_utc"]
    w_end = window["window_end_utc"]

    during = additions[
        additions["timestamp_utc"].between(
            w_start, w_end
        )
    ]

    before = additions[
        additions["timestamp_utc"] < w_start
    ]

    if not during.empty:
        relation = "ADDITION_DURING_WINDOW"
        delta = (
            during["timestamp_utc"].min()
            - w_start
        ).total_seconds()

    elif not before.empty:
        relation = "ADDITION_BEFORE_WINDOW"
        delta = (
            w_start
            - before["timestamp_utc"].max()
        ).total_seconds()

    else:
        relation = "NO_PRIOR_ADDITION"
        delta = None

    results.append({
        "device_id": window["device_id"][:8],
        "window_id": window["window_id"],
        "relation": relation,
        "seconds": delta
    })

result = pd.DataFrame(results)

print("\n=== RESULTS ===")
print(result.to_string(index=False))

print("\nNote:")
print("These are temporal associations only.")
print("A device addition cannot yet be assigned")
print("to a specific Raw Input source.")

result.to_csv(
    "data/processed/phase12_event_analysis.csv",
    index=False
)
