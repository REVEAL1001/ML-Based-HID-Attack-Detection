
import sqlite3
from pathlib import Path

DB = Path(__file__).resolve().parent / "outputs" / "phase26" / "live_monitor.sqlite3"

if not DB.exists():
    raise FileNotFoundError(f"Database not found: {DB}")

# Read-only connection
conn = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)

print("=== PHASE 27: SQLITE DIAGNOSTIC ===")

tables = [
    row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = ?",
        ("table",)
    )
]

print("\nTABLES:")
print(tables)

if "sessions" in tables:
    print("\nSESSION COLUMNS:")
    for column in conn.execute("PRAGMA table_info(sessions)"):
        print(column)

    print("\nSESSION RECORDS:")
    for record in conn.execute("SELECT * FROM sessions"):
        print(record)

    print("\nTOTAL SESSION RECORDS:")
    print(conn.execute(
        "SELECT COUNT(*) FROM sessions"
    ).fetchone()[0])
else:
    print("\nNo 'sessions' table found.")

conn.close()
