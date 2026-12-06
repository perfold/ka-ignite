"""
- creates data/notes.db from shared/schema.sql if it doesn't exist yet
- safe to run again: existing rows are kept
- a database made before 'rejected' was a status is rebuilt once with the current schema, every row kept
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
    add_rejected(conn)
    return conn


# sqlite can't change a check in place, so an older table is copied into a new one, all in one transaction
def add_rejected(conn: sqlite3.Connection) -> None:
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'records'").fetchone()[0]
    if "'rejected'" in sql:
        return
    columns = ", ".join(row["name"] for row in conn.execute("PRAGMA table_info(records)"))  # copied by name, not position
    create = SCHEMA_PATH.read_text().split("CREATE TABLE", 1)[1]  # the table only: the wal pragma can't run in a transaction
    try:
        conn.executescript(f"""
            BEGIN;
            ALTER TABLE records RENAME TO records_old;
            CREATE TABLE {create}
            INSERT INTO records ({columns}) SELECT {columns} FROM records_old;
            DROP TABLE records_old;
            COMMIT;
        """)
    except sqlite3.Error as error:
        conn.rollback()
        raise RuntimeError(
            f"couldn't add 'rejected' to {DB_PATH.relative_to(ROOT)}: {error}. nothing was changed. "
            "stop the screen and the worker, then run: uv run python -m shared.db"
        ) from error
    count = conn.execute("SELECT COUNT(*) FROM records").fetchone()[0]
    print(f"database: records can now be rejected ({count} records kept)")


# set up the database and say how many records it holds
def main():
    conn = connect()
    count = conn.execute("SELECT COUNT(*) FROM records").fetchone()[0]
    conn.close()
    print(f"database ready at {DB_PATH.relative_to(ROOT)} ({count} records)")


if __name__ == "__main__":
    main()
