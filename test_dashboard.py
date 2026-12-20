import tempfile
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
