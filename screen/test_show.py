"""
- checks screen/show.py on a throwaway database: state priority, oldest pending first, ok confirms exactly one row,
  the last note's summary on the ready screen
- run from the repo root: uv run python -m screen.test_show
"""

import os
import tempfile
import time
from pathlib import Path

import shared.db
from screen import show


def main():
    tmp = Path(tempfile.mkdtemp())
    shared.db.DB_PATH = tmp / "notes.db"
    show.STATE = tmp / "state"
    show.NOTES = tmp / "notes"
    conn = shared.db.connect()
    rows = [("n1-1", "n1", "material", "2026-12-05T10:00:00"), ("n1-2", "n1", "time", "2026-12-05T10:00:00"),
            ("n2-1", "n2", "issue", "2026-12-05T11:00:00")]
    with conn:
        conn.executemany("INSERT INTO records (id, note_id, type, transcript, created_at) VALUES (?, ?, ?, 'x', ?)", rows)

    img, target = show.frame(conn)
    assert img.size == (show.W, show.H) and target == "n1-1", target

    show.STATE.write_text("recording\n")
    assert show.frame(conn)[1] is None, "ok must do nothing while recording"
    a, b = show.recording_screen(3.0), show.recording_screen(3.4)
    assert a.tobytes() != b.tobytes(), "the recording pills must move"
    assert a.crop((0, 82, show.W, 84)).getextrema() == ((0, 0),) * 3, "pills must stay above the timer"
    os.utime(show.STATE, (time.time() - 4 * 3600,) * 2)  # file stamped before the pi's clock synced
    assert time.monotonic() - show.read_state()[1] < 5, "the timer must count from when the screen saw recording"
    show.STATE.write_text("ready")

    # every animation moves at first and ends on the still screen
    r = dict(id="x", type="material", item="wood screws 6x60", quantity=2, unit="box", job=None,
             created_at="2026-12-05T10:00:00")
    s = {"time": "10:00", "points": ["2 box screws", "walk 1 h"]}
    for still, at in ((show.record_screen(r, 1), lambda t: show.record_screen(r, 1, t)),
                      (show.summary_screen(s), lambda t: show.summary_screen(s, t)),
                      (show.saved_screen(), show.saved_screen)):
        assert at(0.1).tobytes() != still.tobytes() and at(5).tobytes() == still.tobytes()
    assert show.count(2, 0.1) < 2 == show.count(2, 5) and show.count(3.5, 5) == 3.5
    assert show.working_screen(1.0).tobytes() != show.working_screen(1.2).tobytes(), "the working dots must hop"

    assert show.confirm(conn, "n1-1") and not show.confirm(conn, "n1-1"), "confirm twice must fail the second time"
    assert show.frame(conn)[1] == "n1-2"
    assert show.frame(conn, saved_until=9e12)[1] is None, "ok must do nothing on the saved tick"
    statuses = dict(conn.execute("SELECT id, status FROM records").fetchall())
    assert statuses == {"n1-1": "confirmed", "n1-2": "pending", "n2-1": "pending"}, statuses

    show.NOTES.mkdir()
    (show.NOTES / "n2.json").write_text('{"screen": ["2 box screws", " "]}')
    assert show.frame(conn)[1] == "n1-2", "pending records come before the summary"
    assert show.confirm(conn, "n1-2") and show.confirm(conn, "n2-1")
    s = show.last_summary(conn)
    assert s["points"] == ["2 box screws"] and s["time"] == "11:00", s
    assert show.frame(conn)[0].tobytes() != show.summary_screen(s).tobytes(), "a new summary writes itself first"
    show._shown[1] -= 10  # as if it had been up for 10 s
    assert show.frame(conn)[0].tobytes() == show.summary_screen(s).tobytes(), "a new summary shows on the ready screen"
    os.utime(show.NOTES / "n2.json", (0, 0))
    assert show.frame(conn)[0].tobytes() != show.summary_screen(s).tobytes(), "after a minute: the day's totals again"

    # hold ok: the send screens come before records, ok does nothing on them
    (show.NOTES / "n3.json").write_text("{}")
    with conn:
        conn.execute("INSERT INTO records (id, note_id, type, transcript, created_at) VALUES ('n3-1', 'n3', 'issue', 'x', '2026-12-05T12:00:00')")
    show._send[:] = ["sending", time.monotonic(), ""]
    img, target = show.frame(conn)
    assert target is None and img.tobytes() != show.record_screen(dict(conn.execute("SELECT * FROM records WHERE id = 'n3-1'").fetchone()), 1).tobytes()
    show._send[:] = ["failed", time.monotonic(), "laptop not found"]
    assert show.frame(conn)[0].tobytes() == show.not_sent_screen("laptop not found").tobytes()
    show._send[:] = ["sent", time.monotonic() - show.SENT_FOR, ""]
    assert show.frame(conn)[1] == "n3-1", "after a few seconds: back to the records"
    print("ok")


if __name__ == "__main__":
    main()
