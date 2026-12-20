"""Phase 26: opt-in, foreground-only live HID timing prototype.

Requires phase17_auto_collector.py beside this file and a trusted, previously
created outputs/phase23/keyrecs_rf.joblib. No key contents/identities persisted.

Starts an ordinary focused Raw Input lab window; never registers INPUTSINK.
Windows are scored in a background thread so model inference does not run in
WM_INPUT callbacks. JSON evidence and scores are stored in local SQLite.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import queue
import sqlite3
from contextlib import closing
import threading
from datetime import datetime, timezone

import joblib
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)  # Ensure existing collector's relative paths resolve in CSP.

if os.name != 'nt':
    raise SystemExit('Phase 26 live collection is Windows-only.')

import phase17_auto_collector as collector

MODEL_FILE = ROOT / 'outputs' / 'phase23' / 'keyrecs_rf.joblib'
DB_FILE = ROOT / 'outputs' / 'phase26' / 'live_monitor.sqlite3'
FEATURES = [
    'mean_dwell_ms', 'median_dwell_ms', 'std_dwell_ms',
    'mean_interval_ms', 'median_interval_ms', 'std_interval_ms',
    'iqr_interval_ms', 'mean_flight_ms', 'median_flight_ms',
    'negative_flight_fraction', 'long_interval_fraction',
]

# Keep Phase 17 benign records and event logs untouched.
collector.OUTPUT = Path('data/processed/phase26_raw_windows.csv')
collector.MAPPING_OUTPUT = Path('data/processed/phase26_device_mapping.csv')
collector.EVENTS_OUTPUT = Path('data/phase26_device_events.csv')
collector.TARGET_WINDOWS = 1_000_000  # Recording stops only on explicit Stop/close.


def db_connection():
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_FILE, timeout=20)
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('PRAGMA busy_timeout=20000')
    db.execute('''CREATE TABLE IF NOT EXISTS windows (
        record_id TEXT PRIMARY KEY,
        timestamp_utc TEXT NOT NULL,
        window_start_utc TEXT NOT NULL,
        session_id TEXT NOT NULL,
        device_id TEXT NOT NULL,
        window_id INTEGER NOT NULL,
        rf_score REAL NOT NULL,
        rf_flag INTEGER NOT NULL,
        rule_flag INTEGER NOT NULL,
        median_dwell_ms REAL NOT NULL,
        median_interval_ms REAL NOT NULL,
        mapping_status TEXT NOT NULL DEFAULT 'PENDING',
        event_relation TEXT NOT NULL DEFAULT 'PENDING',
        seconds_from_observed_arrival REAL,
        explain_json TEXT,
        features_json TEXT NOT NULL,
        UNIQUE(session_id, device_id, window_id)
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS sessions (
        session_id TEXT PRIMARY KEY,
        started_utc TEXT NOT NULL,
        stopped_utc TEXT,
        status TEXT NOT NULL
    )''')
    db.commit()
    return db


class Scorer:
    def __init__(self):
        if not MODEL_FILE.is_file():
            raise FileNotFoundError(f'Missing saved Phase 23 model: {MODEL_FILE}')
        # joblib deserializes Python code; only load your OWN trusted model.
        from runtime_checks import load_trusted_model
        bundle = load_trusted_model(MODEL_FILE)
        if not isinstance(bundle, dict) or bundle.get('version') != 1 or bundle.get('features') != FEATURES:
            raise ValueError('Model feature order or version differs from Phase 23. Refusing to score.')
        self.model = bundle['model']
        self.jobs = queue.Queue(maxsize=2000)
        self.failed = False
        self.explainer = None
        try:
            import shap
            self.explainer = shap.TreeExplainer(self.model)
        except (ImportError, Exception) as exc:
            print('SHAP unavailable for live windows (RF predictions still work):', exc, flush=True)
        self.thread = threading.Thread(target=self.work, daemon=True)
        self.thread.start()

    def submit(self, row):
        try:
            self.jobs.put_nowait(dict(row))
        except queue.Full:
            self.failed = True
            print('ERROR: Live scoring queue full: a window was not scored. Investigate performance.', flush=True)

    def explain(self, matrix):
        if self.explainer is None:
            return None
        try:
            raw = self.explainer.shap_values(matrix)
            if isinstance(raw, list):
                contrib = np.asarray(raw[1], dtype=float)[0]
            else:
                arr = np.asarray(raw, dtype=float)
                contrib = arr[0, :, 1] if arr.ndim == 3 else arr[0]
            baseline = np.asarray(self.explainer.expected_value, dtype=float).reshape(-1)
            base = float(baseline[1] if len(baseline) > 1 else baseline[0])
            predicted = float(self.model.predict_proba(matrix)[0, 1])
            if contrib.shape != (len(FEATURES),) or abs(base + contrib.sum() - predicted) > 1e-4:
                raise ValueError('SHAP values did not reconstruct model prediction')
            values = [{'feature': name, 'shap_value': float(value), 'feature_value': float(matrix.iloc[0][name])}
                      for name, value in zip(FEATURES, contrib)]
            return json.dumps({'baseline': base, 'contributions': values}, ensure_ascii=False)
        except Exception as exc:
            print('Live SHAP explanation unavailable for one window:', exc, flush=True)
            return None

    def work(self):
        with closing(db_connection()) as db, db:
            while True:
                row = self.jobs.get()
                try:
                    if row is None:
                        return
                    arr = np.array([float(row[f]) for f in FEATURES], dtype=float)
                    if not np.isfinite(arr).all():
                        raise ValueError('Nonfinite feature value')
                    if not (0 <= float(row['negative_flight_fraction']) <= 1 and
                            0 <= float(row['long_interval_fraction']) <= 1):
                        raise ValueError('Invalid timing fraction')
                    matrix = pd.DataFrame([arr], columns=FEATURES)
                    score = float(self.model.predict_proba(matrix)[0, 1])
                    flag = int(score >= 0.5)
                    rule = int(float(row['median_dwell_ms']) < 20.0)  # Historical development rule only.
                    exp = self.explain(matrix) if flag else None
                    identifier = '|'.join([row['session_id'], row['device_id'], str(row['window_id'])])
                    record_id = hashlib.sha256(identifier.encode('utf-8')).hexdigest()[:16]
                    db.execute('''INSERT OR IGNORE INTO windows
                        (record_id, timestamp_utc, window_start_utc, session_id, device_id, window_id,
                         rf_score, rf_flag, rule_flag, median_dwell_ms, median_interval_ms,
                         explain_json, features_json)
                         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                        (record_id, row['timestamp_utc'], row['window_start_utc'], row['session_id'],
                         row['device_id'], int(row['window_id']), score, flag, rule,
                         float(row['median_dwell_ms']), float(row['median_interval_ms']),
                         exp, json.dumps({f: float(row[f]) for f in FEATURES})))
                    db.commit()
                    print(f"[LIVE] {str(row['device_id'])[:8]} window {row['window_id']} "
                          f"| RF score={score:.3f} | {'REVIEW' if flag else 'No RF alert'} | "
                          f"USB mapping: pending", flush=True)
                except Exception as exc:
                    self.failed = True
                    print('ERROR: Live window scoring failed:', exc, flush=True)
                finally:
                    self.jobs.task_done()

    def drain(self):
        self.jobs.join()


class LiveLab(collector.Lab):
    def __init__(self, scorer):
        super().__init__()
        self.scorer = scorer
        self.live_count = 0

    def start(self, condition):
        super().start(condition)  # Used ONLY as a UI choice; not a ground-truth label.
        self.live_count = 0
        with closing(db_connection()) as db, db:
            db.execute('INSERT INTO sessions(session_id,started_utc,status) VALUES (?,?,?)',
                       (self.session_id, datetime.now(timezone.utc).isoformat(), 'RECORDING'))
            db.commit()
        print('LIVE MODE: Session labels are not inferred. No typed content saved.', flush=True)

    def flush_windows(self, device):
        before = len(self.saved_rows)
        super().flush_windows(device)
        for row in self.saved_rows[before:]:
            self.scorer.submit(row)
            self.live_count += 1

    def stop(self):
        was_running = self.running
        self.running = False
        if was_running:
            self.scorer.drain()
            # Exact path association is resolved after stopping, off the input path.
            mappings = self.save_device_mapping() if self.used_devices else {}
            with closing(db_connection()) as db, db:
                for row in self.saved_rows:
                    mapping = mappings.get(row['device_id'], {})
                    status = mapping.get('mapping_status', 'UNMATCHED')
                    relation, seconds = collector.matching_recent_arrival(
                        mapping.get('pnp_event_hash', ''), row['window_start_utc'], row['window_end_utc'])
                    db.execute('''UPDATE windows SET mapping_status=?, event_relation=?,
                        seconds_from_observed_arrival=? WHERE session_id=? AND device_id=? AND window_id=?''',
                        (status, relation, float(seconds) if seconds != '' else None,
                         row['session_id'], row['device_id'], int(row['window_id'])))
                db.execute('UPDATE sessions SET status=?, stopped_utc=? WHERE session_id=?',
                           ('STOPPED', datetime.now(timezone.utc).isoformat(), self.session_id))
                db.commit()
            print(f'LIVE session saved: {self.live_count} windows; device context finalized.', flush=True)
            if self.scorer.failed:
                print('WARNING: At least one live scoring/explanation failed. Review terminal errors.', flush=True)
        self.reset_pending()
        self.say('Stopped. No typed characters or key identifiers saved. Partial windows discarded.')


def summary():
    if not DB_FILE.exists():
        print('No Phase 26 recordings yet. Run without --summary to open the live lab.')
        return
    with closing(db_connection()) as db, db:
        totals = db.execute('SELECT COUNT(*), COALESCE(SUM(rf_flag),0), COUNT(DISTINCT session_id) FROM windows').fetchone()
        statuses = db.execute('SELECT status,COUNT(*) FROM sessions GROUP BY status').fetchall()
    print('=== PHASE 26 LIVE RESEARCH DATA ===')
    print('Scored windows:', totals[0], '| RF review alerts:', totals[1], '| Sessions:', totals[2])
    print('Session statuses:', statuses)
    print('SQLite:', DB_FILE)


def main():
    ap = argparse.ArgumentParser(description='Foreground-only Raw Input live research detector')
    ap.add_argument('--summary', action='store_true')
    args = ap.parse_args()
    if args.summary:
        summary()
        return
    scorer = Scorer()
    collector.lab = LiveLab(scorer)
    print('=== PHASE 26 LIVE HID RESEARCH MONITOR ===', flush=True)
    print('Opt-in foreground collection; no background monitoring or device blocking.', flush=True)
    print('Buttons select your active keyboard, not benign/attack ground truth.', flush=True)
    try:
        collector.main()
    finally:
        collector.MONITOR_STOP.set()
        scorer.drain()


if __name__ == '__main__':
    main()
