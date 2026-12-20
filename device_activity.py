"""Read-only projection of observed interfaces and scored timing windows."""
import csv
import re
import sqlite3
from contextlib import closing

import pandas as pd


def token(value):
    return value.lower() if isinstance(value, str) and re.fullmatch(r"[0-9a-fA-F]{16}", value) else ""


def activity(root, scored):
    warnings, rows, mapping = [], [], {}

    def read(path):
        if path.is_file():
            try:
                with path.open(encoding="utf-8-sig", newline="") as stream:
                    yield from csv.DictReader(stream, strict=True)
            except (OSError, UnicodeError, csv.Error):
                warnings.append("A device log could only be read in part.")

    for prefix in ("phase26_", "phase17_", "phase19_", ""):
        for r in read(root / "data" / (prefix + "device_events.csv")):
            kind = {"ADDED": "Arrival observed", "REMOVED": "Removal observed"}.get(r.get("event_type"))
            device = token(r.get("device_hash"))
            if kind and device:
                rows.append((r.get("timestamp_utc"), kind, device, "", "", "PnP polling"))
        if prefix:
            for r in read(root / "data/processed" / (prefix + "device_mapping.csv")):
                device = token(r.get("pnp_event_hash"))
                if device and r.get("session_id") and token(r.get("device_id")):
                    mapping.setdefault((r["session_id"], r["device_id"]), set()).add(device)

    def window(r):
        source = token(r.get("device_id"))
        if not source:
            return
        devices = mapping.get((r.get("session_id"), r["device_id"]), set())
        device = next(iter(devices)) if len(devices) == 1 else ""
        kind = "Timing alert" if r.get("rf_flag") == 1 else "Timing window"
        relation = r.get("event_relation")
        association = {"ADDITION_BEFORE_WINDOW": "Arrival before window",
                       "ADDITION_DURING_WINDOW": "Arrival during window"}.get(
                           relation, "Mapped interface" if device else "Session source only")
        rows.append((r.get("timestamp_utc"), kind, device, source, token(r.get("record_id")), association))

    for record in scored.reindex(columns=["device_id", "session_id", "timestamp_utc", "rf_flag", "record_id", "event_relation"]).to_dict("records"):
        window(record)
    db = root / "outputs/phase26/live_monitor.sqlite3"
    if db.is_file():
        try:
            with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as con:
                con.row_factory = sqlite3.Row
                for record in con.execute("SELECT timestamp_utc,session_id,device_id,record_id,rf_flag,event_relation FROM windows"):
                    window(dict(record))
        except sqlite3.Error:
            warnings.append("Live device associations unavailable. Check the monitoring database.")
    frame = pd.DataFrame(rows, columns=["UTC", "Activity", "Interface", "Source", "Record", "Association"])
    frame["UTC"] = pd.to_datetime(frame.UTC, utc=True, errors="coerce", format="mixed")
    return frame.dropna(subset=["UTC"]).drop_duplicates().sort_values("UTC", ascending=False), warnings


def render(st, events):
    st.subheader("Keyboard activity")
    st.caption("Polling reports observation times. Several logical interfaces can share one physical keyboard. Arrival alone does not indicate an attack.")
    if events.empty:
        st.info("No observations saved yet. Activity appears after an authorized monitoring session records changes or timing windows.")
        return
    a, b, c = st.columns(3)
    dates = a.date_input("UTC dates", (events.UTC.min().date(), events.UTC.max().date()))
    kinds = b.multiselect("Activity", sorted(events.Activity.unique()))
    devices = c.multiselect("Interface or session source", sorted((set(events.Interface) | set(events.Source)) - {""}))
    if len(dates) == 2:
        events = events[events.UTC.dt.date.between(*dates)]
    if kinds:
        events = events[events.Activity.isin(kinds)]
    if devices:
        events = events[events.Interface.isin(devices) | events.Source.isin(devices)]
    if events.empty:
        st.info("No observations match these filters.")
        return
    a, b, c = st.columns(3)
    a.metric("Observed interfaces", events.Interface.replace("", None).nunique())
    b.metric("Session sources", events.Source.replace("", None).nunique())
    c.metric("Timing alerts", int(events.Activity.eq("Timing alert").sum()))
    st.markdown("**Latest observation per source**")
    st.dataframe(events.loc[~events.Interface.where(events.Interface.ne(""), events.Source).duplicated()].head(12), hide_index=True)
    st.markdown("**Activity history**")
    st.dataframe(events, hide_index=True, width="stretch")
    st.download_button("Export filtered activity", events.to_csv(index=False), "device_activity.csv")
