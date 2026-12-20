"""Phase 30: reliable opt-in HID timing lab, built on Phase 26.

Requires Windows, phase26_live_monitor.py, phase17_auto_collector.py and your
trusted outputs/phase23/keyrecs_rf.joblib in the same CSP project.

Adds: exclusive monitor-instance lock, safe recovery of stale session statuses,
queue/scoring/persist latency telemetry, and an offline benchmark mode.
No typed content or key identities are persisted. No device blocking.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import queue
import sqlite3
from contextlib import closing
import statistics
import threading
import time

import numpy as np
import pandas as pd

if os.name != "nt":
    raise SystemExit("Phase 30 foreground monitor is Windows-only.")

import msvcrt
import phase26_live_monitor as old

ROOT = Path(__file__).resolve().parent
DB = old.DB_FILE
FEATURES = old.FEATURES
LOCK_PATH = ROOT / "outputs" / "phase26" / "monitor.lock"


def utc():
    return datetime.now(timezone.utc).isoformat()


def ensure_telemetry_schema():
    """Add columns without deleting or rewriting old rows."""
    with closing(old.db_connection()) as con, con:
        cols = {row[1] for row in con.execute("PRAGMA table_info(windows)")}
        for name, datatype in (
            ("received_utc", "TEXT"),
            ("scored_utc", "TEXT"),
            ("persisted_utc", "TEXT"),
            ("queue_wait_ms", "REAL"),
            ("scoring_ms", "REAL"),
            ("submit_to_db_ms", "REAL"),
            ("window_end_to_db_ms", "REAL"),
        ):
            if name not in cols:
                con.execute(f"ALTER TABLE windows ADD COLUMN {name} {datatype}")
        con.execute("""CREATE TABLE IF NOT EXISTS processing_errors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            happened_utc TEXT NOT NULL,
            session_id TEXT,
            device_id TEXT,
            window_id INTEGER,
            error_type TEXT NOT NULL
        )""")
        con.commit()


def recover_old_sessions():
    """Safe only while this process holds the exclusive monitor lock."""
    with closing(old.db_connection()) as con, con:
        stale = con.execute("SELECT session_id FROM sessions WHERE status='RECORDING'").fetchall()
        if stale:
            con.execute("""UPDATE sessions SET status='INTERRUPTED', stopped_utc=?
                         WHERE status='RECORDING'""", (utc(),))
            con.commit()
    if stale:
        print(f"RECOVERY: Marked {len(stale)} stale session(s) INTERRUPTED; existing windows preserved.", flush=True)
    else:
        print("RECOVERY: No stale recording sessions.", flush=True)


class SingleMonitorLock:
    """Windows byte-range advisory lock released automatically on process death."""
    def __enter__(self):
        LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.file = open(LOCK_PATH, "a+b")
        self.file.seek(0, os.SEEK_END)
        if self.file.tell() == 0:
            self.file.write(b"0")
            self.file.flush()
        self.file.seek(0)
        try:
            msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            self.file.close()
            raise RuntimeError("Another Phase 30 monitor may be running. Close it first; no sessions were recovered.") from exc
        return self

    def __exit__(self, exc_type, exc, tb):
        self.file.seek(0)
        try:
            msvcrt.locking(self.file.fileno(), msvcrt.LK_UNLCK, 1)
        finally:
            self.file.close()


class TimedScorer(old.Scorer):
    def __init__(self):
        self.submitted = 0
        self.completed = 0
        self.errors = 0
        super().__init__()  # starts worker thread; worker calls overridden work()

    def submit(self, row):
        payload = dict(row)
        payload["_submitted_perf_ns"] = time.perf_counter_ns()
        payload["_received_utc"] = utc()
        self.submitted += 1
        try:
            self.jobs.put_nowait(payload)
        except queue.Full:
            self.failed = True
            self.errors += 1
            print("ERROR: Scoring queue full, window was not scored.", flush=True)
            self._log_error(payload, "QUEUE_FULL")

    def _log_error(self, row, error_type):
        try:
            with closing(old.db_connection()) as con, con:
                con.execute("""INSERT INTO processing_errors
                    (happened_utc, session_id, device_id, window_id, error_type)
                    VALUES (?, ?, ?, ?, ?)""",
                    (utc(), row.get("session_id"), row.get("device_id"), row.get("window_id"), error_type))
                con.commit()
        except sqlite3.Error as exc:
            print("ERROR: Failed to record processing error:", exc, flush=True)

    def work(self):
        with closing(old.db_connection()) as db, db:
            while True:
                row = self.jobs.get()
                if row is None:
                    self.jobs.task_done()
                    return
                try:
                    scoring_started = time.perf_counter_ns()
                    queue_wait_ms = (scoring_started - row["_submitted_perf_ns"]) / 1e6
                    arr = np.array([float(row[f]) for f in FEATURES], dtype=float)
                    if not np.isfinite(arr).all():
                        raise ValueError("Nonfinite feature value")
                    if not (0 <= float(row["negative_flight_fraction"]) <= 1 and
                            0 <= float(row["long_interval_fraction"]) <= 1):
                        raise ValueError("Invalid timing fraction")
                    matrix = pd.DataFrame([arr], columns=FEATURES)
                    score = float(self.model.predict_proba(matrix)[0, 1])
                    flag = int(score >= 0.5)
                    rule = int(float(row["median_dwell_ms"]) < 20)
                    exp = self.explain(matrix) if flag else None
                    scored_utc = utc()
                    scoring_ms = (time.perf_counter_ns() - scoring_started) / 1e6
                    key = "|".join((row["session_id"], row["device_id"], str(row["window_id"])))
                    record_id = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
                    # Commit before marking the record as persisted.
                    db.execute("""INSERT OR IGNORE INTO windows
                        (record_id, timestamp_utc, window_start_utc, session_id, device_id, window_id,
                         rf_score, rf_flag, rule_flag, median_dwell_ms, median_interval_ms,
                         explain_json, features_json, received_utc, scored_utc, queue_wait_ms, scoring_ms)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (record_id, row["timestamp_utc"], row["window_start_utc"],
                         row["session_id"], row["device_id"], int(row["window_id"]),
                         score, flag, rule, float(row["median_dwell_ms"]),
                         float(row["median_interval_ms"]), exp,
                         json.dumps({f: float(row[f]) for f in FEATURES}),
                         row["_received_utc"], scored_utc, queue_wait_ms, scoring_ms))
                    db.commit()
                    db_done = utc()
                    submit_ms = (time.perf_counter_ns() - row["_submitted_perf_ns"]) / 1e6
                    try:
                        window_end_ms = (datetime.fromisoformat(db_done) -
                                         datetime.fromisoformat(row["timestamp_utc"])).total_seconds() * 1000
                    except ValueError:
                        window_end_ms = None
                    db.execute("""UPDATE windows SET persisted_utc=?, submit_to_db_ms=?,
                        window_end_to_db_ms=? WHERE record_id=? AND persisted_utc IS NULL""",
                        (db_done, submit_ms, window_end_ms, record_id))
                    db.commit()
                    self.completed += 1
                    print(f"[LIVE] {str(row['device_id'])[:8]} window {row['window_id']} | "
                          f"RF={score:.3f} | {'REVIEW' if flag else 'No alert'} | "
                          f"queue={queue_wait_ms:.1f}ms scoring={scoring_ms:.1f}ms "
                          f"submit-to-db={submit_ms:.1f}ms", flush=True)
                except Exception as exc:
                    db.rollback()
                    self.failed = True
                    self.errors += 1
                    print("ERROR: Live window processing failed:", exc, flush=True)
                    self._log_error(row, type(exc).__name__)
                finally:
                    self.jobs.task_done()


class ReliableLab(old.LiveLab):
    def stop(self):
        super().stop()
        if self.scorer.errors:
            print(f"WARNING: {self.scorer.errors} window processing errors this process.", flush=True)


def summary():
    if not DB.exists():
        print("No live database exists yet.")
        return
    with closing(sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)) as con, con:
        cols = {r[1] for r in con.execute("PRAGMA table_info(windows)")}
        totals = con.execute("SELECT COUNT(*), COALESCE(SUM(rf_flag),0), COUNT(DISTINCT session_id) FROM windows").fetchone()
        statuses = con.execute("SELECT status,COUNT(*) FROM sessions GROUP BY status").fetchall()
        error_count = con.execute("SELECT COUNT(*) FROM processing_errors").fetchone()[0] if "processing_errors" in [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")] else 0
        print("=== PHASE 30: RELIABILITY SUMMARY ===")
        print(f"Scored windows: {totals[0]} | Review flags: {totals[1]} | Sessions with windows: {totals[2]}")
        print("Session statuses:", statuses)
        print("Logged processing errors:", error_count)
        for metric in ("queue_wait_ms", "scoring_ms", "submit_to_db_ms", "window_end_to_db_ms"):
            if metric not in cols:
                print(f"{metric}: not yet available")
                continue
            values = [v[0] for v in con.execute(f"SELECT {metric} FROM windows WHERE {metric} IS NOT NULL")]
            if not values:
                print(f"{metric}: no measurements yet")
                continue
            v = sorted(values)
            p95 = v[min(len(v)-1, int(np.ceil(.95 * len(v))) - 1)]
            print(f"{metric}: n={len(v)}, median={statistics.median(v):.2f}ms, p95={p95:.2f}ms, max={v[-1]:.2f}ms")
        print("NOTE: window-end latency is approximate and includes Windows scheduling; dashboard refresh adds up to ~3 seconds.")


def offline_benchmark():
    """Time model scoring on preexisting feature windows; never claim end-to-end latency."""
    path = ROOT / "data" / "processed" / "phase17_benign_auto.csv"
    if not path.exists():
        print("Missing Phase 17 dataset:", path)
        return
    frame = pd.read_csv(path)
    if frame.empty:
        print("No benign feature windows available.")
        return
    # Load only the locally created, trusted model.
    import joblib
    bundle = joblib.load(old.MODEL_FILE)
    if bundle.get("features") != FEATURES:
        raise ValueError("Unexpected model feature order")
    model = bundle["model"]
    x = frame[FEATURES].astype(float)
    times = []
    for i in range(min(len(x), 100)):
        start = time.perf_counter_ns()
        _ = model.predict_proba(x.iloc[[i]])
        times.append((time.perf_counter_ns() - start) / 1e6)
    print("=== OFFLINE INFERENCE MICROBENCHMARK ===")
    print("Windows tested:", len(times))
    print(f"Median predict_proba: {statistics.median(times):.2f} ms")
    print(f"Maximum predict_proba: {max(times):.2f} ms")
    print("Not end-to-end latency, SHAP latency, or a dropped-window benchmark.")


def main():
    parser = argparse.ArgumentParser(description="Reliable opt-in HID timing lab with latency logging")
    parser.add_argument("--summary", action="store_true")
    parser.add_argument("--benchmark", action="store_true", help="offline model timing only; no input capture")
    args = parser.parse_args()
    if args.summary:
        summary()
        return
    if args.benchmark:
        offline_benchmark()
        return
    try:
        with SingleMonitorLock():
            ensure_telemetry_schema()
            recover_old_sessions()
            scorer = TimedScorer()
            old.collector.lab = ReliableLab(scorer)
            print("=== PHASE 30: RELIABLE LIVE HID LAB ===", flush=True)
            print("Opt-in foreground only; typed content never saved; no device blocking.", flush=True)
            try:
                old.collector.main()
            finally:
                old.collector.MONITOR_STOP.set()
                # Stop if the GUI loop exited unexpectedly without its WM_DESTROY handler.
                if old.collector.lab.running:
                    old.collector.lab.stop()
                scorer.drain()
                scorer.jobs.put(None)
                scorer.thread.join(timeout=5)
                print(f"Worker submitted={scorer.submitted}, persisted={scorer.completed}, "
                      f"errors={scorer.errors}.", flush=True)
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
