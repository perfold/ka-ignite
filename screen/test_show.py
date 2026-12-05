"""
- checks screen/show.py on a throwaway database: state priority, oldest pending first, ok confirms exactly one row
- run from the repo root: uv run python -m screen.test_show
"""

import tempfile
from pathlib import Path

import shared.db
from screen import show


def main():
    tmp = Path(tempfile.mkdtemp())
    shared.db.DB_PATH = tmp / "notes.db"
    show.STATE = tmp / "state"
    conn = shared.db.connect()
    rows = [("n1-1", "n1", "material", "2026-12-05T10:00:00"), ("n1-2", "n1", "time", "2026-12-05T10:00:00"),
            ("n2-1", "n2", "issue", "2026-12-05T11:00:00")]
    with conn:
        conn.executemany("INSERT INTO records (id, note_id, type, transcript, created_at) VALUES (?, ?, ?, 'x', ?)", rows)

    img, target = show.frame(conn)
    assert img.size == (show.W, show.H) and target == "n1-1", target

    show.STATE.write_text("recording\n")
    assert show.frame(conn)[1] is None, "ok must do nothing while recording"
    show.STATE.write_text("ready")

    assert show.confirm(conn, "n1-1") and not show.confirm(conn, "n1-1"), "confirm twice must fail the second time"
    assert show.frame(conn)[1] == "n1-2"
    assert show.frame(conn, saved_until=9e12)[1] is None, "ok must do nothing on the saved tick"
    statuses = dict(conn.execute("SELECT id, status FROM records").fetchall())
    assert statuses == {"n1-1": "confirmed", "n1-2": "pending", "n2-1": "pending"}, statuses
    print("ok")


if __name__ == "__main__":
    main()
