import tempfile
import sqlite3
from contextlib import closing
import unittest
from pathlib import Path
from streamlit.testing.v1 import AppTest


class DashboardTests(unittest.TestCase):
    def test_without_history_and_with_alert(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            page = root / "dashboard.py"
            page.write_bytes(Path("phase39_soc_dashboard.py").read_bytes())
            app = AppTest.from_file(str(page), default_timeout=30).run()
            self.assertFalse(list(app.exception))
            self.assertTrue(any("No observations" in x.value for x in app.info))
            folder = root / "outputs/phase23"
            folder.mkdir(parents=True)
            (folder / "scored_windows.csv").write_text(
                "record_id,source_dataset,rf_flag,rf_hid_class_score_uncalibrated,device_id,timestamp_utc\n"
                "aaaaaaaaaaaaaaaa,fixture,1,0.98,bbbbbbbbbbbbbbbb,2026-01-01\n")
            app.run()
            self.assertFalse(list(app.exception))
            next(c for c in app.checkbox if c.label.startswith("Select all")).check().run()
            self.assertTrue(any(x.value == "1 selected" for x in app.caption))
            next(b for b in app.button if b.label == "Clear selection").click().run()
            self.assertTrue(any(x.value == "0 selected" for x in app.caption))

    def test_live_review_persists(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            page = root / "dashboard.py"
            page.write_bytes(Path("phase39_soc_dashboard.py").read_bytes())
            folder = root / "outputs/phase26"
            folder.mkdir(parents=True)
            with closing(sqlite3.connect(folder / "live_monitor.sqlite3")) as con:
                con.executescript("""
                    CREATE TABLE sessions(session_id,started_utc,stopped_utc,status);
                    INSERT INTO sessions VALUES('s','2026-01-01','2026-01-02','STOPPED');
                    CREATE TABLE windows(record_id,session_id,timestamp_utc,device_id,window_id,
                        rf_score,rf_flag,median_dwell_ms,median_interval_ms,event_relation);
                    INSERT INTO windows VALUES('cccccccccccccccc','s','2026-01-01','aaaaaaaaaaaaaaaa',
                        1,0.87,1,60,120,'PENDING');
                """)
            app = AppTest.from_file(str(page), default_timeout=60).run()
            self.assertFalse(list(app.exception))
            next(c for c in app.checkbox if c.label.startswith("Select all")).check().run()
            next(c for c in app.checkbox if c.label.startswith("I understand")).check()
            next(c for c in app.selectbox if c.label.startswith("Set selected")).select("Investigating")
            next(c for c in app.text_area if c.label.startswith("Optional")).input("fixture")
            next(b for b in app.button if b.label.startswith("Save selected")).click().run()
            self.assertFalse(list(app.exception))
            with closing(sqlite3.connect(root / "outputs/phase25/analyst_reviews.sqlite3")) as con:
                self.assertEqual(con.execute("PRAGMA integrity_check").fetchone(), ("ok",))
                self.assertEqual(con.execute("SELECT status,note FROM reviews").fetchall(),
                                 [("Investigating", "fixture")])
