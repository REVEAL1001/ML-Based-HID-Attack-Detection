import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import build_candidate
import phase42_base_builder as base


class BuildTests(unittest.TestCase):
    def test_clean_staging(self):
        with tempfile.TemporaryDirectory() as tmp, patch.multiple(
                base, STAGE=None, BUILD=None, RELEASE=None):
            first = build_candidate.prepare(tmp)
            second = build_candidate.prepare(tmp)
            self.assertNotEqual(first, second)
            for item in first.rglob("*"):
                if item.is_file() and item.suffix != ".pyc":
                    self.assertEqual(item.read_bytes(), (second / item.relative_to(first)).read_bytes())
            data = first / "HIDSecurity/ProjectData"
            self.assertFalse(list(data.rglob("*.sqlite*")))
            self.assertFalse(list(data.rglob("*.csv")))
            self.assertFalse(list(data.rglob("explanations.json")))
            src = first / "build/source"
            tray = (src / "phase38_tray_agent.py").read_text(encoding="utf-8")
            self.assertIn("tray_update(install=True)", tray)
            self.assertNotIn("ShowWindow(_hwnd, SW_SHOW)", tray)
            console = (src / "phase41_unified_console.py").read_text(encoding="utf-8")
            self.assertIn("return soc_ready(self.soc_process)", console)
            self.assertIn("self.withdraw()", console)
            self.assertIn("self.exit_application", console)
            self.assertIn("self._close_console_and_owned_soc()", console)
            self.assertIn("--global.developmentMode=false",
                          (src / "phase42_soc_entry.py").read_text(encoding="utf-8"))
