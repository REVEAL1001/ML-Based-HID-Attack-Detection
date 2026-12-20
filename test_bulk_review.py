"""Test the transactional review update without running Streamlit or touching real data."""
import ast
import sqlite3
from contextlib import closing
import tempfile
from pathlib import Path
from datetime import datetime, timezone
import unittest

TARGET = Path(__file__).with_name('phase39_soc_dashboard.py')
tree = ast.parse(TARGET.read_text(encoding='utf-8'))
node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'save_bulk_reviews')
module = ast.Module(body=[node], type_ignores=[])
code = compile(ast.fix_missing_locations(module), str(TARGET), 'exec')

class BulkReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / 'reviews.sqlite3'
        def conn():
            con = sqlite3.connect(self.db)
            con.execute('CREATE TABLE IF NOT EXISTS reviews(record_id TEXT PRIMARY KEY, status TEXT NOT NULL, note TEXT NOT NULL DEFAULT "", reviewed_utc TEXT NOT NULL)')
            con.commit()
            return con
        ns = {'db_connect': conn, 'sqlite3': sqlite3, 'datetime': datetime, 'timezone': timezone,
              'STATUSES': ['Unreviewed','Investigating','Benign / closed','Needs follow-up']}
        exec(code, ns)
        self.save = ns['save_bulk_reviews']
        self.conn = conn

    def tearDown(self):
        self.tmp.cleanup()

    def get(self):
        with closing(self.conn()) as con:
            return {a:(b,c) for a,b,c in con.execute('SELECT record_id,status,note FROM reviews')}

    def test_bulk_atomic_and_preserve_notes(self):
        self.assertEqual(self.save(['a','b'],'Investigating','Initial note'), 2)
        self.assertEqual(self.save(['a'],'Benign / closed',''), 1)
        self.assertEqual(self.get()['a'], ('Benign / closed','Initial note'))
        self.assertEqual(self.get()['b'], ('Investigating','Initial note'))
        self.save(['a','b'],'Needs follow-up','Additional detail')
        self.assertEqual(self.get()['a'][1], 'Initial note\nAdditional detail')
        self.save(['a'],'Investigating','Replace', replace_notes=True)
        self.assertEqual(self.get()['a'][1], 'Replace')

    def test_rollback_and_boundary(self):
        self.save(["a"], "Investigating", "original")
        with closing(self.conn()) as con:
            con.execute("""CREATE TRIGGER reject_b BEFORE INSERT ON reviews
                WHEN NEW.record_id='b' BEGIN SELECT RAISE(ABORT,'fixture'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.save(["a", "b"], "Needs follow-up", "append")
        with self.assertRaises(ValueError):
            self.save(["a"], "Investigating", "x" * 4000)
        self.assertEqual(self.get(), {"a": ("Investigating", "original")})
        self.assertEqual(self.save(list(map(str, range(1000))), "Investigating", ""), 1000)

    def test_invalid_selection_does_not_write(self):
        for ids in ([],['a','a'],[''],list(map(str,range(1001)))):
            with self.assertRaises(ValueError):
                self.save(ids, 'Investigating','foo')
        with self.assertRaises(ValueError):
            self.save(['a'], 'Unrecognized', 'foo')
        self.assertEqual(self.get(), {})

if __name__ == '__main__':
    unittest.main(verbosity=2)
