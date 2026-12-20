import sqlite3
import tempfile
import unittest
from pathlib import Path
from contextlib import closing

import pandas as pd
from device_activity import activity


class ActivityTests(unittest.TestCase):
    def test_active_and_legacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "data"
            (data / "processed").mkdir(parents=True)
            self.assertTrue(activity(root, pd.DataFrame())[0].empty)
            for prefix in ("phase26_", "phase17_"):
                (data / (prefix + "device_events.csv")).write_text(
                    "timestamp_utc,event_type,device_hash,friendly_name\n"
                    "2026-01-01,ADDED,aaaaaaaaaaaaaaaa,private\n"
                    "invalid,ADDED,aaaaaaaaaaaaaaaa,private\n")
            (data / "processed/phase26_device_mapping.csv").write_text(
                "session_id,device_id,pnp_event_hash\ns,bbbbbbbbbbbbbbbb,aaaaaaaaaaaaaaaa\n")
            folder = root / "outputs/phase26"
            folder.mkdir(parents=True)
            with closing(sqlite3.connect(folder / "live_monitor.sqlite3")) as con:
                con.executescript("""CREATE TABLE windows(timestamp_utc,session_id,device_id,record_id,rf_flag,event_relation);
                    INSERT INTO windows VALUES('2026-01-02','s','bbbbbbbbbbbbbbbb','cccccccccccccccc',1,'PENDING');""")
            frame, errors = activity(root, pd.DataFrame())
            self.assertFalse(errors)
            self.assertEqual(frame.Activity.tolist(), ["Timing alert", "Arrival observed"])
            self.assertEqual(frame.Interface.nunique(), 1)
            self.assertNotIn("private", frame.to_csv())
