import tempfile
import unittest
from pathlib import Path
from runtime_checks import owns_listener, load_trusted_model


class RuntimeTests(unittest.TestCase):
    def test_ownership(self):
        lines = " TCP 127.0.0.1:8501 0.0.0.0:0 LISTENING 123"
        self.assertTrue(owns_listener(lines, 123))
        self.assertFalse(owns_listener(lines, 12))
        self.assertFalse(owns_listener(lines.replace("8501", "8502"), 123))

    def test_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "invalid"
            path.write_bytes(b"fixture")
            with self.assertRaises(ValueError):
                load_trusted_model(path)
        bundle = load_trusted_model(Path("outputs/phase23/keyrecs_rf.joblib"))
        self.assertEqual(bundle["version"], 1)
        self.assertEqual(len(bundle["features"]), 11)
        self.assertEqual(list(bundle["model"].feature_names_in_), bundle["features"])
