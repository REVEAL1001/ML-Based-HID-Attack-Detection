"""Apply opt-in bulk review to the existing Phase 39 SOC dashboard source.

Safe to rerun. Makes a timestamped backup; does not touch SQLite data.
"""
from __future__ import annotations
import argparse
import ast
from datetime import datetime
from pathlib import Path

MARKER = '# PHASE47 BULK REVIEW HELPERS'
HELPERS = '''# PHASE47 BULK REVIEW HELPERS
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
    shared_note = shared_note.strip()[:4000]
    stamp = datetime.now(timezone.utc).isoformat()
    with db_connect() as con:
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
                    note = (current + "\\n" + shared_note).strip()[:4000] if current else shared_note
                else:
                    note = current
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
        # The checkbox is outside the form so it can repopulate editable selection.
        select_all = st.checkbox("Select all filtered alerts", value=False, key=f"{widget_id}_all")
        display["Select"] = select_all
        with st.form(f"{widget_id}_form"):
            edited = st.data_editor(
                display, hide_index=True, use_container_width=True, key=f"{widget_id}_editor_{int(select_all)}",
                disabled=[c for c in display.columns if c != "Select"],
                column_config={"Select": st.column_config.CheckboxColumn("Select", required=True)},
            )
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
                    st.success(f"Saved {changed} analyst reviews locally. No device action taken.")
                    st.rerun()

'''

def apply(original: str) -> str:
    if MARKER in original:
        return original
    # Insert after existing single save_review function before first dashboard body statement.
    anchor = '\n\nst.caption("Research preview · Includes opt-in background monitoring records'
    if original.count(anchor) != 1:
        raise ValueError('Cannot locate unambiguous helper insertion anchor; source unchanged')
    original = original.replace(anchor, '\n\n' + HELPERS + anchor, 1)
    historical_anchor = '        labels = {str(row.record_id): f"{str(row.record_id)[:12]} · {row.source_dataset} · score {float(row.rf_hid_class_score_uncalibrated):.3f}" for _, row in subset.iterrows()}'
    if original.count(historical_anchor) != 1:
        raise ValueError('Historical alert insertion location not found')
    original = original.replace(historical_anchor,
        '        render_bulk_review(subset, get_reviews(), "rf_hid_class_score_uncalibrated", "historical_bulk")\n' + historical_anchor, 1)
    live_anchor = '    options = flagged["record_id"].astype(str).tolist()'
    if original.count(live_anchor) != 1:
        raise ValueError('Live alert insertion location not found')
    original = original.replace(live_anchor,
        '    render_bulk_review(flagged, get_reviews(), "rf_score", "live_bulk")\n' + live_anchor, 1)
    ast.parse(original)
    return original


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', default=str(Path(__file__).resolve().parent))
    parser.add_argument('--check', action='store_true', help='Dry run, validate only')
    args = parser.parse_args()
    source = Path(args.project).expanduser().resolve() / 'phase39_soc_dashboard.py'
    if not source.is_file():
        raise SystemExit(f'ERROR: Dashboard not found: {source}')
    old = source.read_text(encoding='utf-8')
    ast.parse(old)
    new = apply(old)
    if new == old:
        print('ALREADY APPLIED: Phase 47 bulk review is present; no changes made.')
        return
    if args.check:
        print('CHECK PASSED: Existing dashboard structure matches. No changes made.')
        return
    backup = source.with_name(source.name + '.pre_phase47_' + datetime.now().strftime('%Y%m%d_%H%M%S') + '.bak')
    backup.write_text(old, encoding='utf-8')
    source.write_text(new, encoding='utf-8')
    print('SUCCESS: Bulk review added to historical and live alert investigations.')
    print('BACKUP:', backup)
    print('UPDATED:', source)
    print('NEXT: Close packaged executables, rebuild Phase 44, then test selections in the SOC.')

if __name__ == '__main__':
    main()
