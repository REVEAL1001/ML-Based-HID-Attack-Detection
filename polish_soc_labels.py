"""Replace developer phase-number labels in the HID Security Streamlit SOC.

Presentation strings only: retains existing paths, schemas, detector and review logic.
Usage: python polish_soc_labels.py --project C:\\path\\to\\CSP
"""
from __future__ import annotations
import argparse
import ast
from datetime import datetime
from pathlib import Path
import shutil
import sys

REPLACEMENTS = [
    ('st.sidebar.header("Data sources")', 'st.sidebar.header("Data overview")'),
    ('st.sidebar.success(f"Phase 23: {len(scored)} saved windows")', 'st.sidebar.success(f"Historical timing windows: {len(scored):,}")'),
    ('st.sidebar.success(f"Phase 24: {len(explanations)} explanations")', 'st.sidebar.success(f"SHAP explanations: {len(explanations):,}")'),
    ('st.sidebar.caption("Historical files plus optional Phase 26 live-lab records. The dashboard does not collect keyboard input itself.")', 'st.sidebar.caption("Historical analysis and recorded monitoring sessions. This dashboard displays stored data; it does not capture keyboard input.")'),
    ('st.error(f"Missing Phase 23 scored data: `{SCORED}`")', 'st.error("Historical analysis data is unavailable. Confirm the configured data location and generate the analysis export before opening this view.")'),
    ('st.error("Duplicate or missing record identifiers. Re-run Phase 23 scoring to avoid incorrect alert joins.")', 'st.error("Duplicate or missing record identifiers. Regenerate the historical analysis export to restore correct alert associations.")'),
    ('st.info("No SHAP explanation stored for this alert. Re-run Phase 24 after Phase 23 scoring.")', 'st.info("No model explanation is available for this alert. Regenerate explanations from the saved scoring results.")'),
    ('st.subheader("Keyboard-class Plug and Play event history")', 'st.subheader("USB device activity")'),
    ('st.caption("Events from saved Phase 17 and Phase 19 logs. Multiple HID interface entries can represent one physical keyboard. These are not confirmed incidents.")', 'st.caption("Recorded keyboard-device connections and removals. One physical keyboard may appear as several HID interfaces. Device activity alone is not an incident.")'),
    ('st.info("No Phase 17/19 event logs found. This section will populate if data/phase17_device_events.csv or data/phase19_device_events.csv exists.")', 'st.info("No USB connection history is available from the configured event sources. Timing analysis remains accessible; verify the device-event data location if connection history is expected.")'),
    ('st.info("The first versions of the USB monitor use periodic polling. Event times are detection times, not exact connection times.")', 'st.caption("USB events may be detected by periodic polling. Timestamps indicate observation time, not necessarily the exact moment of connection or removal.")'),
    ('st.caption("Model metadata not found at outputs/phase23/model_metadata.json")', 'st.caption("Model metadata is unavailable in the configured data directory.")'),
    ('st.info("No live database yet. Start Phase 26\'s foreground monitor to create one.")', 'st.info("No monitoring-session records are available yet. Start an authorized monitoring session from the employee console to populate this view.")'),
    ('raise ValueError("Unexpected Phase 26 schema; check your collector version.")', 'raise ValueError("Unrecognized monitoring database schema; check collector and dashboard compatibility.")'),
    ('st.subheader("Live lab status")', 'st.subheader("Monitoring activity")'),
    ('"Read-only refresh approximately every 3 seconds. The foreground Windows collector must run separately. "', '"Read-only refresh approximately every 3 seconds. Monitoring is controlled from the employee console. "'),
    ('st.download_button("Export event view (CSV)", chosen.drop(columns="time", errors="ignore").to_csv(index=False).encode("utf-8"), file_name="phase25_usb_events.csv", mime="text/csv")', 'st.download_button("Export USB activity (CSV)", chosen.drop(columns="time", errors="ignore").to_csv(index=False).encode("utf-8"), file_name="usb_device_activity.csv", mime="text/csv")'),
    ('file_name="phase25_scored_windows.csv"', 'file_name="historical_timing_windows.csv"'),
    ('file_name="phase28_live_alert_reviews.csv"', 'file_name="monitoring_alert_reviews.csv"'),
    ('st.sidebar.warning("SHAP files missing — alert scores remain available")', 'st.sidebar.warning("Model explanations unavailable; alert scores remain accessible")'),
]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--project', type=Path, default=Path(__file__).resolve().parent)
    p.add_argument('--check', action='store_true', help='Show pending replacements without editing')
    args = p.parse_args()
    source = args.project.resolve() / 'phase39_soc_dashboard.py'
    if not source.is_file():
        print(f'ERROR: SOC dashboard not found: {source}')
        return 2
    original = source.read_text(encoding='utf-8-sig')
    modified = original
    changed = []
    already = []
    for old, new in REPLACEMENTS:
        if old in modified:
            modified = modified.replace(old, new)
            changed.append(old[:75])
        elif new in modified:
            already.append(new[:75])
        else:
            print('NOTE: This dashboard version does not contain:', old[:100])
    if 'st.sidebar.success(f"Phase 23:' in modified or 'st.sidebar.success(f"Phase 24:' in modified:
        print('ERROR: Main development labels remain; refusing to save.')
        return 2
    try:
        ast.parse(modified, filename=str(source))
    except SyntaxError as exc:
        print(f'ERROR: Updated dashboard has a syntax error: {exc}; no changes made.')
        return 2
    print(f'PRESENTATION LABELS: {len(changed)} updates pending; {len(already)} already updated.')
    if args.check or original == modified:
        print('No files changed.')
        return 0
    backup = source.with_name(f'{source.name}.pre_labels_{datetime.now():%Y%m%d_%H%M%S}.bak')
    shutil.copy2(source, backup)
    source.write_text(modified, encoding='utf-8')
    print('SUCCESS: Dashboard labels polished; underlying data and logic preserved.')
    print('BACKUP:', backup)
    print('UPDATED:', source)
    print('Rebuild packaged SOC after safely stopping the existing application.')
    return 0

if __name__ == '__main__':
    sys.exit(main())
