r"""Phase 28 — historical SOC dashboard plus Phase 26 live-lab investigation.

Run (Windows PowerShell, same Python interpreter used for your CSP scripts):
    & 'c:\Users\samba\AppData\Local\Microsoft\WindowsApps\python3.13.exe' -m streamlit run 'c:\Users\samba\OneDrive\Desktop\CSP\phase28_soc_dashboard.py'

Reads Phase 23/24 reports, plus optional Phase 17/19 USB event logs.
Persists analyst review notes in outputs/phase25/analyst_reviews.sqlite3.
No keyboard capture, automatic remediation, network collection or model training.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
SCORED = ROOT / "outputs" / "phase23" / "scored_windows.csv"
EXPLAIN = ROOT / "outputs" / "phase24" / "explanations.json"
META = ROOT / "outputs" / "phase23" / "model_metadata.json"
OUT = ROOT / "outputs" / "phase25"
DB = OUT / "analyst_reviews.sqlite3"
EVENT_FILES = [
    ROOT / "data" / "phase17_device_events.csv",
    ROOT / "data" / "phase19_device_events.csv",
]
STATUSES = ["Unreviewed", "Investigating", "Benign / closed", "Needs follow-up"]

st.set_page_config(page_title="HID Security | SOC", page_icon="🛡️", layout="wide", initial_sidebar_state="expanded")
st.markdown("""<style>
/* Presentation only: all existing queries, SHAP and analyst-review logic unchanged. */
:root {color-scheme: light;}
.block-container {max-width: 1440px; padding-top: 1.4rem; padding-bottom: 3rem;}
[data-testid="stSidebar"] {background: #101b2a;}
[data-testid="stSidebar"] * {color: #e6edf6 !important;}
[data-testid="stMetric"] {background: #f5f8fc; border: 1px solid #e0e8f0; border-radius: 12px; padding: 16px;}
[data-testid="stMetricLabel"] {font-size: .85rem;}
.stTabs [data-baseweb="tab-list"] {gap: 8px; border-bottom: 1px solid #dfe6ee;}
.stTabs [data-baseweb="tab"] {border-radius: 9px 9px 0 0; padding: 10px 15px;}
.stButton > button[kind="primary"] {border-radius: 9px;}
.soc-head {border:1px solid #dde7ee; background:linear-gradient(110deg,#edf6f4,#f5f8fc); border-radius:14px; padding:18px 22px; margin-bottom:18px;}
.soc-head .eyebrow {color:#317b6b; letter-spacing:2px; font-size:11px; font-weight:700;}
.soc-head h2 {color:#132238; margin:5px 0 3px; font-size:26px; font-weight:740;}
.soc-head p {color:#4f6477; margin:0; font-size:13px;}
</style>""", unsafe_allow_html=True)
st.markdown("""<div class="soc-head"><div class="eyebrow">HID SECURITY / RESEARCH SOC</div><h2>Security operations center</h2><p>Timing-model analysis · Device context · Review-only alerts · Local data</p></div>""", unsafe_allow_html=True)

@st.cache_data(show_spinner=False)
def load_csv(path: str, mtime: float) -> pd.DataFrame:
    return pd.read_csv(path, dtype={"record_id": "string", "device_id": "string", "session_id": "string"})

@st.cache_data(show_spinner=False)
def load_json(path: str, mtime: float) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))

def safe_csv(path: Path) -> pd.DataFrame:
    if not path.is_file():
        return pd.DataFrame()
    try:
        return load_csv(str(path), path.stat().st_mtime)
    except Exception as exc:
        st.error(f"Cannot read {path.name}: {exc}")
        return pd.DataFrame()

def safe_json(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        return load_json(str(path), path.stat().st_mtime)
    except Exception as exc:
        st.warning(f"Cannot read {path.name}: {exc}")
        return {}

def pretty(value, default="Not recorded") -> str:
    if value is None or pd.isna(value):
        return default
    value = str(value).strip()
    return value if value else default

def db_connect():
    OUT.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB, timeout=10)
    con.execute("""CREATE TABLE IF NOT EXISTS reviews (
        record_id TEXT PRIMARY KEY, status TEXT NOT NULL,
        note TEXT NOT NULL DEFAULT '', reviewed_utc TEXT NOT NULL
    )""")
    con.commit()
    return con

def get_reviews() -> dict:
    with db_connect() as con:
        return {r[0]: {"status": r[1], "note": r[2], "reviewed_utc": r[3]}
                for r in con.execute("SELECT record_id,status,note,reviewed_utc FROM reviews")}

def save_review(rid: str, status: str, note: str):
    if status not in STATUSES:
        raise ValueError("Unknown review status")
    stamp = datetime.now(timezone.utc).isoformat()
    with db_connect() as con:
        con.execute("""INSERT INTO reviews (record_id,status,note,reviewed_utc) VALUES (?,?,?,?)
            ON CONFLICT(record_id) DO UPDATE SET status=excluded.status,
              note=excluded.note, reviewed_utc=excluded.reviewed_utc""",
            (rid, status, note[:4000], stamp))
        con.commit()


st.caption("Research preview · Includes opt-in background monitoring records · No device blocking or confirmed malicious-intent decisions")

if not SCORED.is_file():
    st.error(f"Missing Phase 23 scored data: `{SCORED}`")
    st.code("& 'c:\\Users\\samba\\AppData\\Local\\Microsoft\\WindowsApps\\python3.13.exe' 'c:\\Users\\samba\\OneDrive\\Desktop\\CSP\\phase23_detection_engine.py' score --dataset local", language="powershell")
    st.stop()

scored = safe_csv(SCORED)
required = {"record_id", "source_dataset", "rf_flag", "rf_hid_class_score_uncalibrated"}
if scored.empty or not required.issubset(scored.columns):
    st.error("Scored CSV is empty or missing required columns: " + ", ".join(sorted(required - set(scored.columns))))
    st.stop()
if scored.record_id.isna().any() or scored.record_id.duplicated().any():
    st.error("Duplicate or missing record identifiers. Re-run Phase 23 scoring to avoid incorrect alert joins.")
    st.stop()
scored["rf_flag"] = pd.to_numeric(scored["rf_flag"], errors="coerce").fillna(0).astype(int)
scored["rf_hid_class_score_uncalibrated"] = pd.to_numeric(scored["rf_hid_class_score_uncalibrated"], errors="coerce")
scored["record_id"] = scored["record_id"].astype(str)
scored["timestamp_parsed"] = pd.to_datetime(scored.get("timestamp_utc", pd.Series(index=scored.index, dtype="object")), errors="coerce", utc=True)

payload = safe_json(EXPLAIN)
explanations = {str(r["record_id"]): r for r in payload.get("records", []) if isinstance(r, dict) and r.get("record_id")}
metadata = safe_json(META)
reviews = get_reviews()

st.sidebar.header("Data sources")
st.sidebar.success(f"Phase 23: {len(scored)} saved windows")
if explanations:
    st.sidebar.success(f"Phase 24: {len(explanations)} explanations")
else:
    st.sidebar.warning("SHAP files missing — alert scores remain available")
st.sidebar.caption("Historical files plus optional Phase 26 live-lab records. The dashboard does not collect keyboard input itself.")
if st.sidebar.button("Reload saved files", use_container_width=True):
    st.cache_data.clear()
    st.rerun()
st.sidebar.divider()
st.sidebar.info("**Model:** Timing-only Random Forest. USB arrivals are contextual observations, never automatic attack verdicts. RF scores are uncalibrated.")

alerts = scored.loc[scored.rf_flag.eq(1)].copy()
all_events = []
for file in EVENT_FILES:
    data = safe_csv(file)
    if not data.empty and {"timestamp_utc", "event_type"}.issubset(data.columns):
        data = data.copy()
        data["experiment_source"] = file.stem.replace("_device_events", "")
        all_events.append(data)
events = pd.concat(all_events, ignore_index=True) if all_events else pd.DataFrame()
if not events.empty:
    events["time"] = pd.to_datetime(events["timestamp_utc"], errors="coerce", utc=True)
    events = events.sort_values("time", ascending=False)

pages = st.tabs(["Overview", "Alert investigation", "USB events", "Research evaluation", "Live monitoring"])

with pages[0]:
    a, b, c, d = st.columns(4)
    a.metric("Analyzed windows", len(scored))
    b.metric("RF timing alerts", len(alerts))
    c.metric("Mapped PnP windows", int(scored.get("mapping_status", pd.Series(dtype="object")).eq("MATCHED").sum()))
    d.metric("Arrival-associated windows", int(scored.get("event_relation", pd.Series(dtype="object")).isin(["ADDITION_BEFORE_WINDOW", "ADDITION_DURING_WINDOW"]).sum()))
    st.subheader("Recorded dataset overview")
    grouped = scored.groupby("source_dataset", dropna=False).agg(windows=("record_id", "count"), rf_alerts=("rf_flag", "sum")).reset_index()
    st.dataframe(grouped, use_container_width=True, hide_index=True)
    st.subheader("Timing-model scores by dataset")
    chart = scored.groupby(["source_dataset", pd.cut(scored["rf_hid_class_score_uncalibrated"], bins=[-0.001, 0.25, 0.5, 0.75, 1.001], labels=["0–0.25", "0.25–0.50", "0.50–0.75", "0.75–1.00"])], observed=False).size().unstack(fill_value=0)
    st.bar_chart(chart.T)
    st.caption("Model score bins are not calibrated attack probabilities. Results are retrospective, not live monitoring.")
    st.subheader("Latest recorded timing alerts")
    columns = [c for c in ["timestamp_utc", "record_id", "source_dataset", "condition", "rf_hid_class_score_uncalibrated", "event_relation"] if c in alerts.columns]
    st.dataframe(alerts.sort_values("timestamp_parsed", ascending=False)[columns].head(12), hide_index=True, use_container_width=True)

with pages[1]:
    st.subheader("Investigate a saved alert")
    if alerts.empty:
        st.info("No RF alerts in the current saved dataset.")
    else:
        sources = ["All"] + sorted(alerts.source_dataset.dropna().astype(str).unique().tolist())
        selected_source = st.selectbox("Dataset", sources)
        subset = alerts if selected_source == "All" else alerts.loc[alerts.source_dataset == selected_source]
        subset = subset.sort_values("timestamp_parsed", ascending=False)
        labels = {str(row.record_id): f"{str(row.record_id)[:12]} · {row.source_dataset} · score {float(row.rf_hid_class_score_uncalibrated):.3f}" for _, row in subset.iterrows()}
        rid = st.selectbox("Alert", list(labels), format_func=lambda item: labels[item])
        r = subset.loc[subset.record_id.eq(rid)].iloc[0]
        left, right = st.columns([1, 1])
        with left:
            st.metric("HID-like timing model score (uncalibrated)", f"{float(r.rf_hid_class_score_uncalibrated):.3f}")
            st.write("**Timestamp (UTC):**", pretty(r.get("timestamp_utc")))
            st.write("**Source:**", pretty(r.get("source_dataset")))
            st.write("**Session:**", pretty(r.get("session_id")))
            st.write("**Device token:**", pretty(r.get("device_id")))
            st.write("**Median dwell:**", pretty(r.get("median_dwell_ms")), "ms")
            st.write("**Median interval:**", pretty(r.get("median_interval_ms")), "ms")
            st.write("**PnP mapping:**", pretty(r.get("mapping_status")))
            st.write("**Observed arrival:**", pretty(r.get("event_relation")))
            st.caption("PnP mapping and event relationship were not inputs to the Random Forest.")
            st.write("**Reasons:**", pretty(r.get("reasons")))
        with right:
            exp = explanations.get(rid)
            if exp:
                st.write("**SHAP contributions to class-1 output**")
                values = pd.DataFrame(exp.get("contributions", []))
                if {"feature", "shap_value"}.issubset(values.columns):
                    values["shap_value"] = pd.to_numeric(values["shap_value"], errors="coerce")
                    values = values.dropna(subset=["shap_value"])
                    values = values.sort_values("shap_value")
                    st.bar_chart(values.set_index("feature")["shap_value"], horizontal=True)
                    st.dataframe(values[[c for c in ["feature", "feature_value", "shap_value", "direction"] if c in values.columns]], use_container_width=True, hide_index=True)
                st.caption(f"SHAP baseline: {exp.get('model_class_1_baseline', 'N/A')}. Positive values push toward HID-like output; negative toward human-like output.")
            else:
                st.info("No SHAP explanation stored for this alert. Re-run Phase 24 after Phase 23 scoring.")
        st.divider()
        st.write("**Analyst review (local only)**")
        saved = reviews.get(rid, {"status": "Unreviewed", "note": ""})
        with st.form(f"review_{rid}"):
            status = st.selectbox("Review status", STATUSES, index=STATUSES.index(saved["status"]) if saved["status"] in STATUSES else 0)
            note = st.text_area("Investigation notes (avoid personal data)", value=saved["note"], max_chars=4000)
            if st.form_submit_button("Save review"):
                save_review(rid, status, note)
                st.success("Review saved locally. No device action taken.")
        if rid in reviews:
            st.caption("Last saved (UTC): " + reviews[rid]["reviewed_utc"])

with pages[2]:
    st.subheader("Keyboard-class Plug and Play event history")
    st.caption("Events from saved Phase 17 and Phase 19 logs. Multiple HID interface entries can represent one physical keyboard. These are not confirmed incidents.")
    if events.empty:
        st.info("No Phase 17/19 event logs found. This section will populate if data/phase17_device_events.csv or data/phase19_device_events.csv exists.")
    else:
        e1, e2, e3 = st.columns(3)
        e1.metric("Recorded event entries", len(events))
        e2.metric("Additions", int(events.event_type.eq("ADDED").sum()))
        e3.metric("Removals", int(events.event_type.eq("REMOVED").sum()))
        opt = st.multiselect("Event type", sorted(events.event_type.dropna().unique()), default=sorted(events.event_type.dropna().unique()))
        chosen = events[events.event_type.isin(opt)]
        st.dataframe(chosen[[c for c in ["timestamp_utc", "event_type", "friendly_name", "status", "device_hash", "experiment_source"] if c in chosen.columns]], use_container_width=True, hide_index=True)
        st.download_button("Export event view (CSV)", chosen.drop(columns="time", errors="ignore").to_csv(index=False).encode("utf-8"), file_name="phase25_usb_events.csv", mime="text/csv")
    st.info("The first versions of the USB monitor use periodic polling. Event times are detection times, not exact connection times.")

with pages[3]:
    st.subheader("Retrospective research evaluation")
    st.warning("Do not interpret the local pilot's 100% result as production accuracy. Local Flipper windows came from one device and a few runs; the development rule was selected after inspecting the pilot.")
    if "operator_label_for_evaluation_only" in scored:
        evaluation = scored.copy()
        evaluation["operator_label_for_evaluation_only"] = pd.to_numeric(evaluation["operator_label_for_evaluation_only"], errors="coerce")
        evaluation = evaluation[evaluation.operator_label_for_evaluation_only.isin([0, 1])]
        y = evaluation.operator_label_for_evaluation_only.astype(int)
        p = evaluation.rf_flag.astype(int)
        tn = int(((y == 0) & (p == 0)).sum())
        fp = int(((y == 0) & (p == 1)).sum())
        fn = int(((y == 1) & (p == 0)).sum())
        tp = int(((y == 1) & (p == 1)).sum())
        st.write("**Local recorded pilot confusion matrix**")
        st.dataframe(pd.DataFrame([[tn, fp], [fn, tp]], index=["Actual human", "Actual lab HID"], columns=["Predicted human", "Predicted HID-like"]), use_container_width=True)
        m1, m2, m3 = st.columns(3)
        m1.metric("HID recall (pilot)", f"{tp/(tp+fn):.1%}" if tp+fn else "N/A")
        m2.metric("Human false-positive rate (pilot)", f"{fp/(fp+tn):.1%}" if fp+tn else "N/A")
        m3.metric("Observed pilot windows", len(evaluation))
    else:
        st.info("No evaluation labels in scored CSV. Can't compute confusion matrix.")
    st.write("**Recorded sample counts**")
    st.dataframe(scored.groupby("source_dataset").agg(windows=("record_id", "count"), alerts=("rf_flag", "sum")).reset_index(), use_container_width=True, hide_index=True)
    st.write("**Training metadata**")
    if metadata:
        with st.expander("View saved model metadata", expanded=False):
            st.json(metadata)
    else:
        st.caption("Model metadata not found at outputs/phase23/model_metadata.json")
    st.info("KeyRecs supplies human timing data but no USB-arrival features. The saved model is timing-only; the local USB event data provides contextual evidence, not a learned combined-model evaluation.")
    st.download_button("Export scored windows (CSV)", scored.drop(columns="timestamp_parsed", errors="ignore").to_csv(index=False).encode("utf-8"), file_name="phase25_scored_windows.csv", mime="text/csv")


# Phase 28 adds live analytics and review without changing the Phase 26 schema.
# The collector alone receives foreground Raw Input events. Streamlit only reads
# its local SQLite DB. Historical Phase 23/24 data stays untouched.
LIVE_DB = ROOT / "outputs" / "phase26" / "live_monitor.sqlite3"


def read_live_state(limit=500):
    """Return a consistent snapshot; don't create a missing live database."""
    if not LIVE_DB.is_file():
        return None
    with sqlite3.connect(f"file:{LIVE_DB.as_posix()}?mode=ro", uri=True, timeout=5) as con:
        cols = {r[1] for r in con.execute("PRAGMA table_info(windows)")}
        scols = {r[1] for r in con.execute("PRAGMA table_info(sessions)")}
        needed_w = {"record_id", "session_id", "timestamp_utc", "device_id", "window_id", "rf_score", "rf_flag"}
        needed_s = {"session_id", "started_utc", "status"}
        if not needed_w.issubset(cols) or not needed_s.issubset(scols):
            raise ValueError("Unexpected Phase 26 schema; check your collector version.")
        sessions = pd.read_sql_query("SELECT * FROM sessions ORDER BY started_utc DESC", con)
        windows = pd.read_sql_query(
            "SELECT * FROM windows ORDER BY timestamp_utc DESC LIMIT ?", con,
            params=(int(limit),),
        )
        counts = con.execute("""SELECT COUNT(*), COALESCE(SUM(rf_flag),0),
                              COUNT(DISTINCT session_id), COUNT(DISTINCT device_id)
                              FROM windows""").fetchone()
        session_counts = con.execute("""SELECT s.session_id, s.status, s.started_utc, s.stopped_utc,
                              COUNT(w.record_id) AS scored_windows,
                              COALESCE(SUM(w.rf_flag),0) AS rf_alerts
                              FROM sessions s LEFT JOIN windows w ON s.session_id=w.session_id
                              GROUP BY s.session_id ORDER BY s.started_utc DESC""").fetchall()
    return {
        "sessions": sessions, "windows": windows,
        "counts": counts,
        "session_summary": pd.DataFrame(session_counts, columns=[
            "session_id", "status", "started_utc", "stopped_utc", "scored_windows", "rf_alerts"
        ]),
    }


def live_shap_plot(row):
    raw = row.get("explain_json")
    try:
        explanation = json.loads(raw) if isinstance(raw, str) and raw.strip() else None
    except (ValueError, TypeError):
        explanation = None
    if not isinstance(explanation, dict):
        st.info("No valid SHAP explanation saved for this window. Its RF score and device context remain available.")
        return
    vals = pd.DataFrame(explanation.get("contributions", []))
    if not {"feature", "shap_value"}.issubset(vals.columns):
        st.info("Explanation exists, but no feature contributions were saved.")
        return
    vals["shap_value"] = pd.to_numeric(vals["shap_value"], errors="coerce")
    vals = vals.dropna(subset=["shap_value"]).sort_values("shap_value")
    if vals.empty:
        st.info("No valid numerical SHAP contributions.")
        return
    st.bar_chart(vals.set_index("feature")["shap_value"], horizontal=True)
    st.dataframe(vals[[c for c in ["feature", "feature_value", "shap_value"] if c in vals]],
                 use_container_width=True, hide_index=True)
    baseline = explanation.get("baseline")
    st.caption(f"Class-1 reference baseline: {baseline}; contributions sum to the model's score. "
               "Positive pushes toward HID-like. USB arrival is NOT a model feature.")


@st.fragment(run_every="3s")
def live_overview():
    st.subheader("Live lab status")
    st.caption("Read-only refresh approximately every 3 seconds. The foreground Windows collector must run separately. "
               "No covert monitoring, device blocking, or incident confirmation.")
    try:
        snapshot = read_live_state()
    except (sqlite3.Error, ValueError, pd.errors.DatabaseError) as exc:
        st.error(f"Could not read live database: {exc}")
        return
    if snapshot is None:
        st.info("No live database yet. Start Phase 26's foreground monitor to create one.")
        return

    sessions = snapshot["sessions"]
    windows = snapshot["windows"]
    summary = snapshot["session_summary"]
    n_total, n_alerts, n_scored_sessions, n_tokens = snapshot["counts"]
    active = int(sessions["status"].eq("RECORDING").sum()) if not sessions.empty else 0
    stopped = int(sessions["status"].eq("STOPPED").sum()) if not sessions.empty else 0
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Active sessions", active)
    c2.metric("Completed sessions", stopped)
    c3.metric("Sessions with scored windows", int(n_scored_sessions))
    c4.metric("Total registered sessions", len(sessions))
    c5, c6, c7, c8 = st.columns(4)
    c5.metric("Total scored windows", int(n_total))
    c6.metric("RF review alerts", int(n_alerts))
    c7.metric("Device tokens observed", int(n_tokens))
    c8.metric("Latest window batch", len(windows))
    if active:
        st.info("A recording is in progress. USB mapping may show PENDING until Stop + Save.")
    else:
        st.caption("No session is currently recording; prior scored windows remain available.")
    st.caption("Session counts include zero-window sessions. 'Sessions with scored windows' counts distinct session IDs in windows. "
               "Only the latest 500 windows are shown below, while metrics cover the entire database.")

    st.subheader("Session history")
    if summary.empty:
        st.info("No sessions registered.")
    else:
        st.dataframe(summary, hide_index=True, use_container_width=True)
    if windows.empty:
        st.info("No completed 30-pair windows yet.")
        return
    st.subheader("Recent live scoring")
    fields = [x for x in ["timestamp_utc", "session_id", "device_id", "window_id", "rf_score", "rf_flag",
                          "mapping_status", "event_relation"] if x in windows.columns]
    st.dataframe(windows[fields].head(60), use_container_width=True, hide_index=True)
    st.line_chart(windows.iloc[::-1].set_index("timestamp_utc")["rf_score"],
                  y_label="HID class score (uncalibrated)")
    st.caption("Alerts are timing-model flags requiring analyst review, not confirmed attacks. "
               "A matched USB addition is contextual evidence only.")


def live_investigation():
    st.subheader("Review live timing alerts")
    st.caption("This investigation panel does not auto-refresh while you type. "
               "Use Refresh investigation data to see new alerts without interrupting notes.")
    if st.button("Refresh investigation data", key="refresh_live_review"):
        st.rerun()
    try:
        snapshot = read_live_state(limit=1000)
    except (sqlite3.Error, ValueError, pd.errors.DatabaseError) as exc:
        st.error(f"Could not read live alerts: {exc}")
        return
    if snapshot is None or snapshot["windows"].empty:
        st.info("No scored windows to investigate.")
        return
    live = snapshot["windows"].copy()
    live["rf_flag"] = pd.to_numeric(live["rf_flag"], errors="coerce").fillna(0).astype(int)
    flagged = live.loc[live["rf_flag"].eq(1)].copy()
    review_state = get_reviews()
    if flagged.empty:
        st.info("No timing alerts in the latest 1,000 scored windows.")
        return
    flagged["review_status"] = flagged["record_id"].astype(str).map(
        lambda rid: review_state.get(rid, {}).get("status", "Unreviewed")
    )
    a, b, c = st.columns(3)
    a.metric("Visible alerts", len(flagged))
    b.metric("Unreviewed", int(flagged.review_status.eq("Unreviewed").sum()))
    c.metric("Reviewed / in progress", int(flagged.review_status.ne("Unreviewed").sum()))
    statuses = ["All"] + STATUSES
    status_choice = st.selectbox("Filter by review status", statuses, key="live_status_filter")
    if status_choice != "All":
        flagged = flagged.loc[flagged.review_status.eq(status_choice)]
    st.dataframe(flagged[[x for x in ["timestamp_utc", "record_id", "device_id", "rf_score",
                                     "mapping_status", "event_relation", "review_status"] if x in flagged]],
                 use_container_width=True, hide_index=True)
    if flagged.empty:
        st.info("No alerts with this review status.")
        return
    options = flagged["record_id"].astype(str).tolist()
    labels = {str(r.record_id): f"{str(r.record_id)[:12]} · score {float(r.rf_score):.3f} · {r.review_status}"
              for _, r in flagged.iterrows()}
    rid = st.selectbox("Select a timing alert", options, format_func=lambda x: labels[x], key="phase28_alert")
    row = flagged.loc[flagged.record_id.astype(str).eq(rid)].iloc[0]
    left, right = st.columns(2)
    with left:
        st.metric("HID-like class score (uncalibrated)", f"{float(row.rf_score):.3f}")
        st.write("**Recorded time UTC:**", pretty(row.get("timestamp_utc")))
        st.write("**Session:**", pretty(row.get("session_id")))
        st.write("**Device token:**", pretty(row.get("device_id")))
        st.write("**Median dwell:**", f"{float(row.median_dwell_ms):.2f} ms")
        st.write("**Median inter-key interval:**", f"{float(row.median_interval_ms):.2f} ms")
        st.write("**PnP mapping:**", pretty(row.get("mapping_status")))
        st.write("**USB arrival context:**", pretty(row.get("event_relation")))
        if "seconds_from_observed_arrival" in row and pd.notna(row["seconds_from_observed_arrival"]):
            st.write("**Time from observed arrival to window:**", f"{float(row.seconds_from_observed_arrival):.2f} s")
        st.write("**20 ms development rule:**", "Flagged" if int(row.get("rule_flag", 0)) else "Not flagged")
    with right:
        st.write("**SHAP: per-window timing explanation**")
        live_shap_plot(row)
    st.info("This is an investigation of HID-like timing, not verification of malicious activity. "
            "USB context is shown separately; analyst decisions do not affect connected hardware.")

    saved = review_state.get(rid, {"status": "Unreviewed", "note": ""})
    with st.form(f"live_review_{rid}"):
        status = st.selectbox("Analyst status", STATUSES,
                              index=STATUSES.index(saved["status"]) if saved["status"] in STATUSES else 0)
        note = st.text_area("Analyst notes (no sensitive data)", value=saved["note"], max_chars=4000)
        if st.form_submit_button("Save analyst review"):
            save_review(rid, status, note)
            st.success("Saved to your local review database. No device action taken.")
            st.rerun()
    if rid in review_state:
        st.caption("Last reviewed UTC: " + review_state[rid]["reviewed_utc"])

    # Export all selected records from this recent investigation snapshot, with
    # review statuses, but without full per-window feature payloads or key data.
    export = snapshot["windows"].loc[snapshot["windows"].rf_flag.eq(1)].copy()
    export["analyst_status"] = export["record_id"].astype(str).map(
        lambda key: review_state.get(key, {}).get("status", "Unreviewed"))
    export["analyst_note"] = export["record_id"].astype(str).map(
        lambda key: review_state.get(key, {}).get("note", ""))
    export_fields = [x for x in ["record_id", "timestamp_utc", "session_id", "device_id", "window_id", "rf_score",
                                  "rf_flag", "median_dwell_ms", "median_interval_ms", "mapping_status", "event_relation",
                                  "analyst_status", "analyst_note"] if x in export]
    st.download_button("Export visible recent alert records and reviews (CSV)",
                       data=export[export_fields].to_csv(index=False).encode("utf-8"),
                       file_name="phase28_live_alert_reviews.csv", mime="text/csv")
    st.caption("Export contains the latest 1,000-window snapshot at most. No typed text or key identities are collected.")


with pages[4]:
    live_view, investigate_view = st.tabs(["Live overview", "Investigate live alerts"])
    with live_view:
        live_overview()
    with investigate_view:
        live_investigation()

st.divider()
st.caption("CSP research prototype · Historical data + voluntary foreground live lab · "
           "No automatic keyboard blocking · No production-valid attack accuracy or confirmed security incidents")
