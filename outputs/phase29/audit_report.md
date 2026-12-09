# Phase 29 — HID Detection Project Audit

Generated UTC: 2026-12-09T15:35:56.044008+00:00

**Checks:** 57 | **Failures:** 0 | **Warnings:** 2 | **Missing:** 0

This audit does not certify production security or generalization. It did not load the model or collect any keyboard content.

## Findings

- **PASS — Python syntax: phase17_auto_collector.py:** compiles
- **PASS — Python syntax: phase23_detection_engine.py:** compiles
- **PASS — Python syntax: phase24_shap_explain.py:** compiles
- **PASS — Python syntax: phase26_live_monitor.py:** compiles
- **PASS — Python syntax: phase28_soc_dashboard.py:** compiles
- **INFO — Live inference architecture:** Worker queue present
- **WARN — Interrupted-stop recovery:** Unexpected process termination can leave sessions RECORDING; verify recovery policy
- **WARN — Scoring latency:** No independently measured end-to-end latency or missed-window benchmark supplied
- **INFO — Dashboard investigation scope:** Investigation view is bounded to recent rows; do not present as entire alert history
- **PASS — Saved RF artifact:** 8961290 bytes, SHA256 1704a07e828dc3da...
- **INFO — Model safety:** Not loading joblib during audit; joblib files must be trusted
- **PASS — Model metadata:** Readable JSON
- **INFO — Training provenance:** ['human_features.csv (KeyRecs)', 'machine_features.csv (synthetic)']
- **PASS — Local test-data leakage declaration:** False
- **PASS — Calibration labeling:** RF scores marked uncalibrated
- **PASS — Research limitations documented:** 4 model limitations
- **PASS — File: human_features.csv:** 18267 rows
- **PASS — keyrecs finite features:** 0 invalid rows
- **PASS — keyrecs negative_flight_fraction:** 0 out-of-range rows
- **PASS — keyrecs long_interval_fraction:** 0 out-of-range rows
- **PASS — File: machine_features.csv:** 1800 rows
- **PASS — synthetic finite features:** 0 invalid rows
- **PASS — synthetic negative_flight_fraction:** 0 out-of-range rows
- **PASS — synthetic long_interval_fraction:** 0 out-of-range rows
- **PASS — File: phase17_benign_auto.csv:** 44 rows
- **PASS — human finite features:** 0 invalid rows
- **PASS — human negative_flight_fraction:** 0 out-of-range rows
- **PASS — human long_interval_fraction:** 0 out-of-range rows
- **PASS — human 30-pair windows:** 0 invalid rows
- **PASS — human unique window IDs:** 0 duplicates
- **PASS — human label consistency:** 0 unexpected labels
- **PASS — File: phase19_attack_lab.csv:** 12 rows
- **PASS — attack finite features:** 0 invalid rows
- **PASS — attack negative_flight_fraction:** 0 out-of-range rows
- **PASS — attack long_interval_fraction:** 0 out-of-range rows
- **PASS — attack 30-pair windows:** 0 invalid rows
- **PASS — attack unique window IDs:** 0 duplicates
- **PASS — attack label consistency:** 0 unexpected labels
- **PASS — Attack scenario coverage:** {'command_delay': 6, 'no_delay': 3, 'command_and_string_delay': 3}
- **PASS — File: scored_windows.csv:** 56 rows
- **PASS — Historical record IDs:** 0 duplicates
- **PASS — Historical RF scores:** 0 flag inconsistencies, 0 invalid scores
- **PASS — Historical SHAP JSON:** Top-level type: dict
- **PASS — SQLite quick_check:** ok
- **PASS — Live session inventory:** 4 registered, 3 scored, statuses {'STOPPED': 4}
- **PASS — Live orphan windows:** 0 records lack a registered session
- **PASS — Live duplicate windows:** 0 duplicated identity groups
- **PASS — Live RF flag consistency:** 0 invalid scores or mismatched flags
- **PASS — Stopped-session context finalized:** 0 pending rows
- **PASS — Session timestamp consistency:** 0 unexpected status/timestamp combinations
- **PASS — Live SHAP coverage:** 0 flagged windows without explanation
- **PASS — Live SHAP reconstruction:** 61 checked; 0 malformed; 0 mismatches; max error 2.220446e-15
- **INFO — Live alert ground truth:** Live RF alerts have no verified operator labels; alert proportion is NOT detection accuracy
- **PASS — Analyst review persistence:** 0 saved; 0 empty identifiers/statuses
- **INFO — Analyst review export:** CSV download must still be manually tested in Streamlit; audit checks persisted rows only
- **INFO — Generalization limitation:** Existing physical tests involve one Flipper Zero; internal holdout includes familiar synthetic scenario families
- **INFO — Security assessment limit:** Static checks and database integrity are not a penetration test, privacy proof, latency benchmark, or production certification

## Recorded metrics

```json
{
  "model_sha256": "1704a07e828dc3da752bc8bf246e615bd2c2f589e9314522f3eac7dea2c8084e",
  "model_internal_group_holdout": {
    "tn": 3725,
    "fp": 40,
    "fn": 32,
    "tp": 328,
    "hid_precision": 0.8913,
    "hid_recall": 0.9111,
    "hid_f1": 0.9011,
    "human_fpr": 0.0106
  },
  "keyrecs_windows": 18267,
  "keyrecs_participants": 99,
  "synthetic_windows": 1800,
  "synthetic_run_ids": 600,
  "human_windows": 44,
  "human_participant_ids": 3,
  "human_run_ids": 5,
  "human_session_ids": 5,
  "attack_windows": 12,
  "attack_participant_ids": 1,
  "attack_run_ids": 4,
  "attack_session_ids": 4,
  "attack_scenarios": {
    "command_delay": 6,
    "no_delay": 3,
    "command_and_string_delay": 3
  },
  "historical_scored_windows": 56,
  "historical_rf_alerts": 12,
  "live_scored_windows": 66,
  "live_rf_alerts": 61,
  "live_scored_sessions": 3,
  "live_device_tokens": 4,
  "live_registered_sessions": 4,
  "live_session_statuses": {
    "STOPPED": 4
  },
  "saved_analyst_reviews": 0
}
```

## Next engineering checks

1. Verify abnormal shutdown and session recovery on Windows.
2. Benchmark event loss and scoring latency with benign authorized lab inputs.
3. Verify analyst notes persist and exports match SQLite records.
4. Assess unseen-scenario and unfamiliar-device generalization; pilot results are not production metrics.
5. Keep data provenance, synthetic and physical findings, and privacy limitations explicit in dissertation.
