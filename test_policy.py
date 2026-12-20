import tempfile
import unittest
from pathlib import Path
import phase41_policy as policy


class PolicyTests(unittest.TestCase):
    def test_scope(self):
        data = policy.default_data()
        narrow = policy.from_data(data)
        self.assertTrue(narrow.includes(("NOTEPAD.EXE", 1)))
        self.assertFalse(narrow.includes(("other.exe", 1)))
        data["mode"] = "exclude_listed"
        with self.assertRaises(ValueError):
            policy.from_data(data)
        broad = policy.from_data(dict(data, broad_scope_acknowledged=True))
        self.assertFalse(broad.includes(("KeePass.exe", 1)))
        self.assertTrue(broad.includes(("other.exe", 1)))
        for scope in (None, ("other.exe", 0), ("", 1), ("other.exe",)):
            self.assertFalse(broad.includes(scope))

    def test_invalid_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scope.json"
            self.assertEqual(policy.load_policy(path).mode, "allow_only")
            for invalid in ("null", "{", "[]"):
                path.write_text(invalid)
                with self.assertRaises(ValueError):
                    policy.load_policy(path)
