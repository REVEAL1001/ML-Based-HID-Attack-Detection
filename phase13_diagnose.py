import pandas as pd

mapping = pd.read_csv(
    "data/processed/phase13_device_mapping.csv",
    dtype=str
).fillna("")

windows = pd.read_csv(
    "data/processed/windows_raw_input_features_v3.csv",
    dtype=str
).fillna("")

events = pd.read_csv(
    "data/device_events.csv",
    dtype=str
).fillna("")

# Examine only the latest timing session.
session = windows["session_id"].iloc[-1]

mapping = mapping[
    mapping["session_id"] == session
].drop_duplicates("device_id", keep="last")

print("=== PHASE 13 DIAGNOSTIC ===")
print("Session:", session)

print("\nDevice mappings:")

for _, device in mapping.iterrows():

    device_id = device["device_id"]
    status = device["mapping_status"]
    event_hash = device["pnp_event_hash"]

    related_events = events[
        events["device_hash"] == event_hash
    ] if event_hash else events.iloc[:0]

    print("\nDevice:", device_id[:8])
    print("Mapping status:", status)
    print("PnP hash available:", bool(event_hash))
    print("Matching event records:", len(related_events))

    if not related_events.empty:
        print(
            related_events[
                ["timestamp_utc", "event_type"]
            ].to_string(index=False)
        )

print("\n=== OVERALL EVENT LOG ===")
print(events["event_type"].value_counts())

print("\nUnique event device hashes:",
      events["device_hash"].nunique())
