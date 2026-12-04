"""
- creates data/notes.db from shared/schema.sql if it doesn't exist yet
- safe to run again: existing rows are kept
- other code imports connect() to get a ready-to-use connection
- run from the repo root: uv run python -m shared.db
"""

import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "shared" / "schema.sql"
DB_PATH = ROOT / "data" / "notes.db"


# open the database, creating it and the records table first if needed
def connect() -> sqlite3.Connection:
    if not SCHEMA_PATH.exists():
        raise FileNotFoundError(
            f"schema not found at {SCHEMA_PATH}. pull the latest repo, it should be in shared/"
        )
    DB_PATH.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row  # rows act like dicts: row["item"]
    conn.executescript(SCHEMA_PATH.read_text())  # "if not exists", so a no-op once set up
    return conn


# set up the database and say how many records it holds
def main():
    conn = connect()
    count = conn.execute("SELECT COUNT(*) FROM records").fetchone()[0]
    conn.close()
    print(f"database ready at {DB_PATH.relative_to(ROOT)} ({count} records)")


if __name__ == "__main__":
    main()
