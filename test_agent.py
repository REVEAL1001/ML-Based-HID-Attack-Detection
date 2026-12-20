"""Exercise scope boundaries and persistence without starting any input window."""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import phase41_employee_agent as agent
import phase41_policy as policy


class AgentTests(unittest.TestCase):
    def test_offline_queue_and_error_recovery(self):
        engine = agent.tray.reliable
        with tempfile.TemporaryDirectory() as tmp, patch.object(engine.old, "DB_FILE", Path(tmp) / "fixture.db"):
            engine.ensure_telemetry_schema()
            scorer = engine.TimedScorer()
            values = dict.fromkeys(engine.FEATURES, 50.0)
            values.update(session_id="fixture", device_id="aaaaaaaaaaaaaaaa", window_id=1,
                          timestamp_utc=engine.utc(), window_start_utc=engine.utc(),
                          negative_flight_fraction=0.0, long_interval_fraction=0.0)
            try:
                scorer.submit(dict(values, negative_flight_fraction=2, window_id=0))
                scorer.submit(values)
                scorer.submit(values)
            finally:
                scorer.jobs.put(None)
                scorer.thread.join(timeout=60)
            self.assertFalse(scorer.thread.is_alive())
            with closing(sqlite3.connect(engine.old.DB_FILE)) as db:
                self.assertEqual(db.execute("SELECT error_type FROM processing_errors").fetchall(),
                                 [("ValueError",)])
                records = db.execute("SELECT window_id,rf_score,submit_to_db_ms FROM windows").fetchall()
                self.assertEqual(len(records), 1)
                window, score, latency = records[0]
                self.assertEqual(window, 1)
                self.assertTrue(0 <= score <= 1)
                self.assertGreaterEqual(latency, 0)

    def test_boundaries(self):
        lab = agent.ControlledLab(None, policy.from_data(policy.default_data()))
        self.assertFalse(lab.running)
        lab.running = True
        lab.active = True
        lab.last_scope = ("notepad.exe", 1)
        with patch.object(agent.tray.base.BackgroundLab, "on_input") as dispatch, \
                patch.object(agent, "log_control"), patch.object(agent, "foreground_program") as foreground:
            for scope in (("notepad.exe", 2), ("other.exe", 3), None):
                lab.completed["fixture"].append(None)
                foreground.return_value = scope
                lab.on_input(None)
                self.assertFalse(lab.completed)
            self.assertEqual(dispatch.call_count, 1)
            lab.completed["fixture"].append(None)
            lab.pause_or_resume()
            self.assertFalse(lab.completed)
            lab.on_input(None)
            self.assertEqual(dispatch.call_count, 1)

    def test_gate(self):
        collector = agent.tray.collector
        lab = agent.ControlledLab(None, policy.from_data(policy.default_data()))
        with patch.object(collector, "lab", lab), patch.object(agent, "_original_append_csv") as save:
            for running, paused in [(False, False), (True, True), (True, False)]:
                lab.running = running
                lab.paused_by_user = paused
                agent.consent_gated_append_csv(collector.EVENTS_OUTPUT, [], {"friendly_name": "private"})
            save.assert_called_once()
            self.assertEqual(save.call_args.args[2]["friendly_name"], "")

    def test_recovery_and_lock(self):
        engine = agent.tray.reliable
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(engine.old, "DB_FILE", Path(tmp) / "test.db"), \
                patch.object(engine, "LOCK_PATH", Path(tmp) / "test.lock"), engine.SingleMonitorLock():
            with self.assertRaises(RuntimeError):
                with engine.SingleMonitorLock():
                    self.fail("Duplicate engine lock opened")
            for _ in range(2):
                engine.ensure_telemetry_schema()
            with closing(engine.old.db_connection()) as db:
                db.executescript("""INSERT INTO sessions VALUES('a','2026-01-01',NULL,'RECORDING');
                    INSERT INTO sessions VALUES('b','2026-01-01','2026-01-02','STOPPED');""")
            engine.recover_old_sessions()
            with closing(sqlite3.connect(engine.old.DB_FILE)) as db:
                self.assertEqual(db.execute("SELECT status FROM sessions ORDER BY session_id").fetchall(),
                                 [("INTERRUPTED",), ("STOPPED",)])
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
