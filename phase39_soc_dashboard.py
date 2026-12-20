"""Local research SOC. Reads saved records only."""
from __future__ import annotations

from contextlib import closing
import hashlib
import device_activity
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
STATUSES = ["Unreviewed", "Investigating", "Benign / closed", "Needs follow-up"]

st.set_page_config(page_title="HID Security | SOC", page_icon="🛡️", layout="wide", initial_sidebar_state="expanded")
st.markdown("""<style>
:root { color-scheme: dark !important; }
html, body, [data-testid="stApp"], [data-testid="stAppViewContainer"],
[data-testid="stMain"], .stApp { background: #0B1320 !important; color: #EAF1FA !important; }
[data-testid="stHeader"] { background: rgba(11, 19, 32, .9) !important; }
[data-testid="stToolbar"] { background: transparent !important; }
.block-container { max-width: 1490px !important; padding: 2rem 2.5rem 4rem !important; }
[data-testid="stSidebar"] { background: #101F30 !important; border-right: 1px solid #25384C !important; }
[data-testid="stSidebar"] * { color: #DCEAF7 !important; }
[data-testid="stSidebar"] [data-testid="stSidebarContent"] { padding-top: 1.25rem; }
[data-testid="stMetric"] { background: #142539 !important; border: 1px solid #28425A !important; border-radius: 15px !important; padding: 19px 22px !important; box-shadow: 0 5px 22px rgba(0,0,0,.11) !important; }
[data-testid="stMetric"] [data-testid="stMetricLabel"],
[data-testid="stMetric"] [data-testid="stMetricLabel"] * { color: #AAC3D8 !important; font-size: .85rem !important; }
[data-testid="stMetric"] [data-testid="stMetricValue"],
[data-testid="stMetric"] [data-testid="stMetricValue"] * { color: #F6FAFF !important; font-weight: 750 !important; font-variant-numeric: tabular-nums; }
[data-testid="stMetric"] [data-testid="stMetricDelta"] { color: #64D5AD !important; }
.soc-head { background: linear-gradient(110deg,#112B3A,#16223A) !important; border: 1px solid #2D4F65 !important; border-radius: 18px !important; padding: 24px 30px !important; box-shadow:0 12px 30px rgba(0,0,0,.16); }
.soc-head .eyebrow { color: #71DFC0 !important; font-size: 11px !important; letter-spacing: 2px !important; }
.soc-head h2 { color: #F4F9FF !important; font-size: clamp(24px,2vw,33px) !important; line-height:1.24 !important; }
.soc-head p { color: #BDD4E4 !important; font-size: 13px !important; }
.stTabs [data-baseweb="tab-list"] { border-bottom: 1px solid #304359 !important; gap: 8px !important; }
.stTabs [data-baseweb="tab"] { color: #BBD0DE !important; border-radius: 8px 8px 0 0; padding: 12px 15px !important; }
.stTabs [aria-selected="true"] { color: #70DFC0 !important; border-bottom-color: #60D7B3 !important; background: #15283A !important; }
[data-testid="stDataFrame"], [data-testid="stTable"] { border: 1px solid #34485B !important; border-radius: 12px !important; overflow: hidden; }
[data-testid="stDataFrame"] * { scrollbar-color: #496378 #132333; }
[data-testid="stVerticalBlock"] h1, [data-testid="stVerticalBlock"] h2,
[data-testid="stVerticalBlock"] h3, [data-testid="stVerticalBlock"] h4 { color: #EEF6FF !important; }
[data-testid="stMarkdownContainer"] > p, [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] * { color: #B7C9D8 !important; }
[data-testid="stAlert"] { border-radius: 12px !important; }
.stButton > button { border-radius: 10px !important; min-height: 40px; }
.stButton > button[kind="primary"] { background: #158B76 !important; color: #FFFFFF !important; border-color: #158B76 !important; }
.stButton > button[kind="primary"]:hover { background: #0D7967 !important; }
/* PHASE46 SOC THEME: END */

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
    with closing(db_connect()) as con:
        return {r[0]: {"status": r[1], "note": r[2], "reviewed_utc": r[3]}
                for r in con.execute("SELECT record_id,status,note,reviewed_utc FROM reviews")}

def save_review(rid: str, status: str, note: str):
    if status not in STATUSES:
        raise ValueError("Unknown review status")
    stamp = datetime.now(timezone.utc).isoformat()
    with closing(db_connect()) as con:
        con.execute("""INSERT INTO reviews (record_id,status,note,reviewed_utc) VALUES (?,?,?,?)
            ON CONFLICT(record_id) DO UPDATE SET status=excluded.status,
              note=excluded.note, reviewed_utc=excluded.reviewed_utc""",
            (rid, status, note[:4000], stamp))
        con.commit()


# PHASE47 BULK REVIEW HELPERS
# Analyst reviews are local workflow classifications, NOT verified attacks.
def save_bulk_reviews(record_ids: list[str], status: str, shared_note: str,
                      replace_notes: bool = False) -> int:
    """Update explicit selected records atomically, keeping old notes by default."""
    if status not in STATUSES:
        raise ValueError("Unknown review status")
    if not isinstance(record_ids, list) or not record_ids:
        raise ValueError("Select at least one alert")
    if len(record_ids) != len(set(record_ids)):
        raise ValueError("Duplicate alert identifiers in selection")
    if len(record_ids) > 1000:
        raise ValueError("Select at most 1,000 alerts per operation")
    if any(not isinstance(rid, str) or not rid.strip() for rid in record_ids):
        raise ValueError("Invalid alert identifier")
    from contextlib import closing
    shared_note = shared_note.strip()
    stamp = datetime.now(timezone.utc).isoformat()
    with closing(db_connect()) as con:
        # BEGIN IMMEDIATE ensures one transaction and no partial commit on errors.
        con.execute("BEGIN IMMEDIATE")
        try:
            old = {}
            for start in range(0, len(record_ids), 400):
                chunk = record_ids[start:start + 400]
                placeholders = ",".join("?" for _ in chunk)
                old.update({rid: note for rid, note in con.execute(
                    f"SELECT record_id,note FROM reviews WHERE record_id IN ({placeholders})", chunk
                )})
            rows = []
            for rid in record_ids:
                # A blank common note doesn't destroy existing investigation notes.
                current = old.get(rid, "")
                if replace_notes and shared_note:
                    note = shared_note
                elif shared_note:
                    note = current + "\n" + shared_note if current else shared_note
                else:
                    note = current
                if len(note) > 4000:
                    raise ValueError("Combined notes exceed 4,000 characters")
                rows.append((rid, status, note, stamp))
            con.executemany("""INSERT INTO reviews(record_id,status,note,reviewed_utc)
                VALUES(?,?,?,?) ON CONFLICT(record_id) DO UPDATE SET
                status=excluded.status, note=excluded.note,
                reviewed_utc=excluded.reviewed_utc""", rows)
            con.commit()
        except Exception:
            con.rollback()
            raise
    return len(rows)


def render_bulk_review(alert_rows: pd.DataFrame, review_map: dict,
                       score_column: str, widget_id: str) -> None:
    """Select a subset of currently filtered alerts; never update invisible rows."""
    if alert_rows.empty:
        return
    rows = alert_rows.copy()
    rows["record_id"] = rows["record_id"].astype(str)
    if rows.record_id.isna().any() or rows.record_id.duplicated().any():
        st.error("Bulk review disabled: missing or duplicate record identifiers.")
        return
    # Prevent an unexpectedly huge update; show explicit boundary.
    if len(rows) > 1000:
        st.warning("Bulk review is limited to the first 1,000 filtered alerts. Narrow the filter.")
        rows = rows.head(1000)
    rows["Current status"] = rows["record_id"].map(
        lambda rid: review_map.get(rid, {}).get("status", "Unreviewed"))
    display = pd.DataFrame({
        "Select": False,
        "Alert ID": rows["record_id"],
        "Current status": rows["Current status"],
    })
    if score_column in rows:
        display["RF score"] = pd.to_numeric(rows[score_column], errors="coerce").round(3)
    if "device_id" in rows:
        display["Device token"] = rows["device_id"].astype(str)
    with st.expander(f"Bulk review ({len(rows)} filtered alerts)", expanded=False):
        st.caption("Select specific alerts or choose Select all filtered. Changes affect only the rows shown here, not the entire database. These are analyst workflow statuses, not confirmed security incidents.")
        revision = widget_id + "_revision"
        digest = hashlib.sha256(json.dumps(display["Alert ID"].tolist()).encode()).hexdigest()
        widget_id += digest + str(st.session_state.get(revision, 0))
        left, right = st.columns(2)
        if right.button("Clear selection", key=widget_id + "_clear"):
            st.session_state[revision] = st.session_state.get(revision, 0) + 1
            st.rerun()
        select_all = left.checkbox("Select all filtered alerts", key=widget_id + "_all")
        display["Select"] = select_all
        edited = st.data_editor(
            display, hide_index=True, width="stretch", key=f"{widget_id}_editor_{int(select_all)}",
            disabled=[c for c in display.columns if c != "Select"],
            column_config={"Select": st.column_config.CheckboxColumn("Select", required=True)},
        )
        st.caption(f"{int(edited.Select.sum())} selected")
        with st.form(f"{widget_id}_form", clear_on_submit=True):
            target = st.selectbox("Set selected alerts to", STATUSES, key=f"{widget_id}_status")
            note = st.text_area("Optional shared note (avoid personal information)",
                                max_chars=4000, key=f"{widget_id}_note")
            replace = st.checkbox("Replace existing notes with the shared note (otherwise append)",
                                  value=False, key=f"{widget_id}_replace")
            confirmed = st.checkbox("I understand this will update all selected alerts", value=False,
                                    key=f"{widget_id}_confirm")
            submitted = st.form_submit_button("Save selected reviews", type="primary")
        if submitted:
            selected_ids = edited.loc[edited["Select"].fillna(False).astype(bool), "Alert ID"].astype(str).tolist()
            if not confirmed:
                st.error("Confirm the bulk update before saving.")
            elif not selected_ids:
                st.warning("No alerts selected. Nothing changed.")
            else:
                try:
                    allowed = set(rows.record_id.tolist())
                    if not set(selected_ids).issubset(allowed):
                        raise ValueError("Selection contains an alert outside the current filter")
                    changed = save_bulk_reviews(selected_ids, target, note, replace_notes=replace)
                except (sqlite3.Error, ValueError) as exc:
                    st.error(f"Bulk review failed; no partial updates were saved: {exc}")
                else:
                    st.session_state[revision] = st.session_state.get(revision, 0) + 1
                    st.session_state["receipt"] = f"Saved {changed} reviews locally."
                    st.rerun()



st.caption("Research preview · Includes opt-in background monitoring records · No device blocking or confirmed malicious-intent decisions")

scored = safe_csv(SCORED)
required = ["record_id", "source_dataset", "rf_flag", "rf_hid_class_score_uncalibrated"]
if not set(required).issubset(scored) or scored.record_id.isna().any() or scored.record_id.duplicated().any():
    st.sidebar.info("Historical analysis unavailable. Monitoring and device records remain accessible.")
    scored = pd.DataFrame(columns=required)
scored["rf_flag"] = pd.to_numeric(scored["rf_flag"], errors="coerce").fillna(0).astype(int)
scored["rf_hid_class_score_uncalibrated"] = pd.to_numeric(scored["rf_hid_class_score_uncalibrated"], errors="coerce")
scored["record_id"] = scored["record_id"].astype(str)
scored["timestamp_parsed"] = pd.to_datetime(scored.get("timestamp_utc", pd.Series(index=scored.index, dtype="object")), errors="coerce", utc=True)

payload = safe_json(EXPLAIN)
explanations = {str(r["record_id"]): r for r in payload.get("records", []) if isinstance(r, dict) and r.get("record_id")}
metadata = safe_json(META)
reviews = get_reviews()
if "receipt" in st.session_state:
    st.success(st.session_state.pop("receipt"))

st.sidebar.header("Data overview")
st.sidebar.success(f"Historical timing windows: {len(scored):,}")
if explanations:
    st.sidebar.success(f"SHAP explanations: {len(explanations):,}")
else:
    st.sidebar.warning("Model explanations unavailable; alert scores remain accessible")
st.sidebar.caption("Historical analysis and recorded monitoring sessions. This dashboard displays stored data; it does not capture keyboard input.")
if st.sidebar.button("Reload saved files", width="stretch"):
    st.cache_data.clear()
    st.rerun()
st.sidebar.divider()
st.sidebar.info("**Model:** Timing-only Random Forest. USB arrivals are contextual observations, never automatic attack verdicts. RF scores are uncalibrated.")

alerts = scored.loc[scored.rf_flag.eq(1)].copy()
events, activity_warnings = device_activity.activity(ROOT, scored)

pages = st.tabs(["Overview", "Historical alerts", "USB Devices", "Research evaluation", "Monitoring", "About"])

with pages[5]:
    st.subheader("HID Security · Research candidate 1")
    st.write("Random Forest · 11 timing features · local analysis")
    st.caption("Process names cannot identify password fields. Pause before entering sensitive information.")
    st.caption("Local users with file access can read saved timing summaries and analyst notes. No automatic deletion is configured.")
    st.code(str(ROOT), language=None)
    if metadata:
        st.write("Model trained (UTC)", metadata.get("trained_utc", "Unavailable"))

with pages[0]:
    a, b, c, d = st.columns(4)
    live_count = active_count = 0
    live_ids = set()
    live_path = ROOT / "outputs/phase26/live_monitor.sqlite3"
    if live_path.is_file():
        try:
            with closing(sqlite3.connect(live_path.as_uri() + "?mode=ro", uri=True)) as con:
                con.execute("BEGIN")
                live_count = con.execute("SELECT COUNT(*) FROM windows").fetchone()[0]
                live_ids = {row[0] for row in con.execute("SELECT record_id FROM windows WHERE rf_flag=1")}
                active_count = con.execute("SELECT COUNT(*) FROM sessions WHERE status='RECORDING'").fetchone()[0]
        except sqlite3.Error:
            st.warning("Monitoring totals may be incomplete.")
    alert_ids = live_ids | set(alerts.record_id)
    a.metric("Analyzed windows", len(scored) + live_count)
    b.metric("Review alerts", len(alert_ids))
    c.metric("Unreviewed", sum(reviews.get(k, {}).get("status", "Unreviewed") == "Unreviewed" for k in alert_ids))
    d.metric("Recording sessions", active_count)
    st.caption("Review recent flags under Monitoring → Investigate live alerts. Historical exports have a separate review tab.")
    st.subheader("Recent device activity")
    st.dataframe(events.head(6), hide_index=True)
    if not scored.empty:
        st.subheader("Recorded dataset overview")
        grouped = scored.groupby("source_dataset", dropna=False).agg(windows=("record_id", "count"), rf_alerts=("rf_flag", "sum")).reset_index()
        st.dataframe(grouped, width="stretch", hide_index=True)
        st.subheader("Timing-model scores by dataset")
        chart = scored.groupby(["source_dataset", pd.cut(scored["rf_hid_class_score_uncalibrated"], bins=[-0.001, 0.25, 0.5, 0.75, 1.001], labels=["0–0.25", "0.25–0.50", "0.50–0.75", "0.75–1.00"])], observed=False).size().unstack(fill_value=0)
        st.bar_chart(chart.T)
        st.caption("Model score bins are not calibrated attack probabilities. Results are retrospective, not live monitoring.")
        st.subheader("Latest recorded timing alerts")
        columns = [c for c in ["timestamp_utc", "record_id", "source_dataset", "condition", "rf_hid_class_score_uncalibrated", "event_relation"] if c in alerts.columns]
        st.dataframe(alerts.sort_values("timestamp_parsed", ascending=False)[columns].head(12), hide_index=True, width="stretch")


def filter_alerts(frame, score, prefix):
    with st.expander("Search and filters"):
        query = st.text_input("Alert ID or device token", key=prefix + "_query").strip()
        bounds = st.slider("RF score", 0.0, 1.0, (0.0, 1.0), key=prefix + "_bounds")
        times = pd.to_datetime(frame.timestamp_utc, utc=True, errors="coerce", format="mixed") if "timestamp_utc" in frame else None
        mask = frame[score].between(*bounds)
        if times is not None and times.notna().any():
            period = st.date_input("Limit to UTC dates", (), key=prefix + "_dates")
            if len(period) == 2:
                mask &= times.dt.date.between(*period)
        if query:
            match = frame.record_id.astype(str).str.contains(query, regex=False, case=False)
            if "device_id" in frame:
                match |= frame.device_id.astype(str).str.contains(query, regex=False, case=False)
            mask &= match
        return frame.loc[mask]


with pages[1]:
    st.subheader("Investigate a saved alert")
    if alerts.empty:
        st.info("No RF alerts in the current saved dataset.")
    else:
        sources = ["All"] + sorted(alerts.source_dataset.dropna().astype(str).unique().tolist())
        selected_source = st.selectbox("Dataset", sources)
        subset = alerts if selected_source == "All" else alerts.loc[alerts.source_dataset == selected_source]
        subset = subset.sort_values("timestamp_parsed", ascending=False)
        status_filter = st.multiselect("Review status", STATUSES)
        if status_filter:
            subset = subset[subset.record_id.map(lambda k: reviews.get(k, {}).get("status", "Unreviewed")).isin(status_filter)]
        subset = filter_alerts(subset, "rf_hid_class_score_uncalibrated", "history")
        if subset.empty:
            st.info("No historical alerts match these filters.")
    if not alerts.empty and not subset.empty:
        render_bulk_review(subset, get_reviews(), "rf_hid_class_score_uncalibrated", "historical_bulk")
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
                    st.dataframe(values[[c for c in ["feature", "feature_value", "shap_value", "direction"] if c in values.columns]], width="stretch", hide_index=True)
                st.caption(f"SHAP baseline: {exp.get('model_class_1_baseline', 'N/A')}. Positive values push toward HID-like output; negative toward human-like output.")
            else:
                st.info("No model explanation is available for this alert. Regenerate explanations from the saved scoring results.")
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
    for warning in activity_warnings:
        st.warning(warning)
    device_activity.render(st, events)

with pages[3]:
    st.subheader("Retrospective research evaluation")
    st.error("Previously unseen synthetic strategies produced near-zero detection in earlier tests.")
    st.markdown("""| Experiment | Reported result |
| --- | --- |
| Random Forest | 98.3% accuracy · 91.11% synthetic recall · 1.06% human false positives · F1 0.901 |
| Rule baseline | 94.42% accuracy · 68.47% precision · 66.94% recall · F1 0.677 |
| Isolation Forest | 0% HID detection · 3.82% human false positives |
| Physical pilot | 44/44 human windows correct · 12/12 emulated windows flagged |""")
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
        st.dataframe(pd.DataFrame([[tn, fp], [fn, tp]], index=["Actual human", "Actual lab HID"], columns=["Predicted human", "Predicted HID-like"]), width="stretch")
        m1, m2, m3 = st.columns(3)
        m1.metric("HID recall (pilot)", f"{tp/(tp+fn):.1%}" if tp+fn else "N/A")
        m2.metric("Human false-positive rate (pilot)", f"{fp/(fp+tn):.1%}" if fp+tn else "N/A")
        m3.metric("Observed pilot windows", len(evaluation))
    else:
        st.info("No evaluation labels in scored CSV. Can't compute confusion matrix.")
    st.write("**Recorded sample counts**")
    st.dataframe(scored.groupby("source_dataset").agg(windows=("record_id", "count"), alerts=("rf_flag", "sum")).reset_index(), width="stretch", hide_index=True)
    st.write("**Training metadata**")
    if metadata:
        with st.expander("View saved model metadata", expanded=False):
            st.json(metadata)
    else:
        st.caption("Model metadata is unavailable in the configured data directory.")
    st.info("KeyRecs supplies human timing data but no USB-arrival features. The saved model is timing-only; the local USB event data provides contextual evidence, not a learned combined-model evaluation.")
    st.download_button("Export scored windows (CSV)", scored.drop(columns="timestamp_parsed", errors="ignore").to_csv(index=False).encode("utf-8"), file_name="historical_timing_windows.csv", mime="text/csv")


# Phase 28 adds live analytics and review without changing the Phase 26 schema.
# The collector alone receives foreground Raw Input events. Streamlit only reads
# its local SQLite DB. Historical Phase 23/24 data stays untouched.
LIVE_DB = ROOT / "outputs" / "phase26" / "live_monitor.sqlite3"


def read_live_state(limit=500):
    """Return a consistent snapshot; don't create a missing live database."""
    if not LIVE_DB.is_file():
        return None
    with closing(sqlite3.connect(LIVE_DB.as_uri() + "?mode=ro", uri=True, timeout=5)) as con:
        con.execute("BEGIN")
        cols = {r[1] for r in con.execute("PRAGMA table_info(windows)")}
        scols = {r[1] for r in con.execute("PRAGMA table_info(sessions)")}
        needed_w = {"record_id", "session_id", "timestamp_utc", "device_id", "window_id", "rf_score", "rf_flag"}
        needed_s = {"session_id", "started_utc", "status"}
        if not needed_w.issubset(cols) or not needed_s.issubset(scols):
            raise ValueError("Unrecognized monitoring database schema; check collector and dashboard compatibility.")
        sessions = pd.read_sql_query("SELECT * FROM sessions ORDER BY started_utc DESC", con)
        windows = pd.read_sql_query(
            "SELECT * FROM windows ORDER BY timestamp_utc DESC LIMIT ?", con,
            params=(int(limit),),
        )
        counts = con.execute("""SELECT COUNT(*), COALESCE(SUM(rf_flag),0),
                              COUNT(DISTINCT session_id), COUNT(DISTINCT device_id)
                              FROM windows""").fetchone()
        errors = con.execute("SELECT COUNT(*) FROM processing_errors").fetchone()[0] if con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='processing_errors'").fetchone() else None
        session_counts = con.execute("""SELECT s.session_id, s.status, s.started_utc, s.stopped_utc,
                              COUNT(w.record_id) AS scored_windows,
                              COALESCE(SUM(w.rf_flag),0) AS rf_alerts
                              FROM sessions s LEFT JOIN windows w ON s.session_id=w.session_id
                              GROUP BY s.session_id ORDER BY s.started_utc DESC""").fetchall()
    return {
        "sessions": sessions, "windows": windows,
        "counts": counts, "errors": errors,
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
                 width="stretch", hide_index=True)
    baseline = explanation.get("baseline")
    st.caption(f"Class-1 reference baseline: {baseline}; contributions sum to the model's score. "
               "Positive pushes toward HID-like. USB arrival is NOT a model feature.")


@st.fragment(run_every="3s")
def live_overview():
    st.subheader("Monitoring activity")
    st.caption("Read-only refresh approximately every 3 seconds. Monitoring is controlled from the employee console. "
               "No covert monitoring, device blocking, or incident confirmation.")
    try:
        snapshot = read_live_state()
    except (sqlite3.Error, ValueError, pd.errors.DatabaseError) as exc:
        st.error(f"Could not read live database: {exc}")
        return
    if snapshot is None:
        st.info("No monitoring-session records are available yet. Start an authorized monitoring session from the employee console to populate this view.")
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
    if snapshot["errors"]:
        st.warning(f"Recorded processing errors across all sessions · {snapshot['errors']}")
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
        st.dataframe(summary, hide_index=True, width="stretch")
    if windows.empty:
        st.info("No completed 30-pair windows yet.")
        return
    st.subheader("Recent live scoring")
    st.caption(f"Last scored window (UTC) · {windows.iloc[0].timestamp_utc}")
    if "submit_to_db_ms" in windows:
        latency = pd.to_numeric(windows.submit_to_db_ms, errors="coerce").dropna()
        if not latency.empty:
            st.caption(f"Median submission to storage · {latency.median():.1f} ms")
    fields = [x for x in ["timestamp_utc", "session_id", "device_id", "window_id", "rf_score", "rf_flag",
                          "mapping_status", "event_relation"] if x in windows.columns]
    st.dataframe(windows[fields].head(60), width="stretch", hide_index=True)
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
    flagged = filter_alerts(flagged, "rf_score", "live")
    st.dataframe(flagged[[x for x in ["timestamp_utc", "record_id", "device_id", "rf_score",
                                     "mapping_status", "event_relation", "review_status"] if x in flagged]],
                 width="stretch", hide_index=True)
    if flagged.empty:
        st.info("No alerts with this review status.")
        return
    render_bulk_review(flagged, get_reviews(), "rf_score", "live_bulk")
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
        st.write("**20 ms timing rule:**", "Flagged" if int(row.get("rule_flag", 0)) else "Not flagged")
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
    export = flagged.copy()
    export["analyst_status"] = export["record_id"].astype(str).map(
        lambda key: review_state.get(key, {}).get("status", "Unreviewed"))
    export["analyst_note"] = export["record_id"].astype(str).map(
        lambda key: review_state.get(key, {}).get("note", ""))
    # Treat analyst input as text when the CSV is opened in a spreadsheet.
    export["analyst_note"] = export.analyst_note.map(
        lambda value: "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value)
    export_fields = [x for x in ["record_id", "timestamp_utc", "session_id", "device_id", "window_id", "rf_score",
                                  "rf_flag", "median_dwell_ms", "median_interval_ms", "mapping_status", "event_relation",
                                  "analyst_status", "analyst_note"] if x in export]
    st.download_button("Export visible recent alert records and reviews (CSV)",
                       data=export[export_fields].to_csv(index=False).encode("utf-8"),
                       file_name="monitoring_alert_reviews.csv", mime="text/csv")
    st.caption("Export contains the latest 1,000-window snapshot at most. No typed text or key identities are collected.")


with pages[4]:
    live_view, investigate_view = st.tabs(["Live overview", "Investigate live alerts"])
    with live_view:
        live_overview()
    with investigate_view:
        live_investigation()

st.divider()
st.caption("Local research use only · No automatic blocking · Timing flags require analyst review")
