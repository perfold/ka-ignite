"""
- checks screen/show.py on a throwaway database: state priority, oldest pending first, ok confirms exactly one row,
  the last note's summary on the ready screen, talk discards (rejected, row kept)
- run from the repo root: uv run python -m screen.test_show
"""

import os
import queue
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
    show.STATE.write_text("missed\n")
    img, target = show.frame(conn)
    assert target is None, "ok and talk must do nothing on didn't catch that"
    assert img.tobytes() != show.record_screen(dict(conn.execute("SELECT * FROM records WHERE id = 'n1-1'").fetchone()), 3).tobytes()
    show._seen[1] -= show.MISSED_FOR + 1  # as if it had been up for longer than MISSED_FOR
    assert show.frame(conn)[1] == "n1-1", "after a few seconds: back to the records, though the word stays"
    show.STATE.write_text("ready")

    # every animation moves at first and ends on the still screen
    r = dict(id="x", type="material", item="wood screws 6x60", quantity=2, unit="box", job=None,
             created_at="2026-12-05T10:00:00")
    s = {"time": "10:00", "points": ["2 box screws", "walk 1 h"]}
    for still, at in ((show.record_screen(r, 1), lambda t: show.record_screen(r, 1, t)),
                      (show.summary_screen(s), lambda t: show.summary_screen(s, t)),
                      (show.saved_screen(), show.saved_screen),
                      (show.discarded_screen(), show.discarded_screen),
                      (show.missed_screen(), show.missed_screen)):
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

    # talk discards the record on screen: rejected and kept, and a discarded note's summary is skipped
    assert show.reject(conn, "n3-1") and not show.reject(conn, "n3-1"), "discard twice must fail the second time"
    assert not show.confirm(conn, "n3-1"), "a discarded record can't be confirmed by a late ok"
    assert conn.execute("SELECT status FROM records WHERE id = 'n3-1'").fetchone()[0] == "rejected", "the row is kept"
    img, target = show.frame(conn, saved_until=9e12, discarded=True)
    assert target is None, "ok and talk must do nothing on the discarded cross"
    assert img.tobytes() != show.frame(conn, saved_until=9e12)[0].tobytes(), "discarded must not look like saved"
    assert show.last_summary(conn)["time"] == "11:00", "the summary must skip the discarded note"

    # earbuds: no file means no check, a fake bluetoothctl answers, and the bar warns only when they're not connected
    show.EARBUDS = tmp / "earbuds"
    assert show.earbuds_connected() is None, "no data/earbuds: no check"
    (tmp / "bin").mkdir()
    fake = tmp / "bin" / "bluetoothctl"
    fake.write_text('#!/bin/sh\nif [ "$2" = "AA:BB" ]; then echo "\tConnected: yes"; else echo "\tConnected: no"; fi\n')
    fake.chmod(0o755)
    os.environ["PATH"] = f"{tmp / 'bin'}{os.pathsep}{os.environ['PATH']}"
    show.EARBUDS.write_text("AA:BB\n")
    assert show.earbuds_connected() is True
    show.EARBUDS.write_text("CC:DD\n")
    assert show.earbuds_connected() is False
    bar_of = lambda img: img.crop((0, show.H - 18, show.W, show.H)).tobytes()  # the clock may tick, the bar won't
    plain = bar_of(show.ready_screen([]))
    show._earbuds[0] = False
    assert bar_of(show.ready_screen([])) != plain, "not connected: the bar must warn"
    assert bar_of(show.summary_screen(s)) != plain, "the summary screen's bar too"
    show._earbuds[0] = True
    assert bar_of(show.ready_screen([])) == plain, "connected: the bar as before"
    show._earbuds[0] = None

    # talk with no record on the screen: connect, record, stop. fakes stand in for pipeline/record.py
    beeps, stopped = [], []
    show._beep[0] = lambda times, long=False: beeps.append((times, long))
    real = (show.record.earbuds_address, show.record.connect, show.record.start, show.record.stop,
            show.record.write_state, show.record.live)
    lives = []
    show.record.live = lambda path: lives.append(len(beeps)) or True  # beeps so far when the mic came on
    show.record.earbuds_address = lambda: "AA:BB"
    show.record.connect = lambda address: time.sleep(0.3) or True  # slow enough to see connecting on the screen
    show.record.start = lambda address: ("proc", tmp / "note.wav")
    show.record.stop = lambda proc, path: stopped.append(path) or path
    show.record.write_state = lambda word: show.STATE.write_text(word)  # the test's state file, never data/state

    def settle(phase):  # the start runs in its own thread
        end = time.monotonic() + 2
        while show._rec[0] != phase and time.monotonic() < end:
            time.sleep(0.01)

    show.toggle_recording()
    assert show._rec[0] == "connecting" and show.frame(conn)[1] is None
    assert bar_of(show.frame(conn)[0]) == bar_of(show.working_screen(0, "connecting…", "earbuds"))
    settle("recording")
    assert show.STATE.read_text() == "recording" and beeps == [(1, False)], (show.STATE.read_text(), beeps)
    assert lives == [0], "the start beep must come after the mic is live, not before"
    show.toggle_recording()
    assert show._rec[0] == "recording" and not stopped, "a press right after the start is the button bouncing"
    show._rec[3] -= show.MIN_RECORD_S
    show.toggle_recording()
    assert show._rec[0] is None and stopped and beeps[-1] == (2, False) and show.STATE.read_text() == "working"
    show.toggle_recording()
    assert show._rec[0] is None, "the stop press bouncing must not start the next recording"
    show._stopped[0] -= show.MIN_RECORD_S
    show.record.stop = lambda proc, path: None  # too short to be a note
    show.toggle_recording()
    settle("recording")
    show._rec[3] -= show.MIN_RECORD_S
    show.toggle_recording()
    assert show.STATE.read_text() == "missed", "a slip says didn't catch that"
    show._stopped[0] -= show.MIN_RECORD_S
    show.record.connect = lambda address: False  # earbuds in the case
    show.toggle_recording()
    settle(None)
    assert beeps[-1] == (1, True) and show._earbuds[0] is False, "an error beep and the red bar, no recording"
    (show.record.earbuds_address, show.record.connect, show.record.start, show.record.stop,
     show.record.write_state, show.record.live) = real
    show._earbuds[0] = None

    # the buttons on gpiozero's pretend pins: short presses act when let go, both held sends,
    # and a sync let go too soon does nothing at all
    from gpiozero import Device
    from gpiozero.pins.mock import MockFactory

    Device.pin_factory = MockFactory()
    show.HOLD_S = 0.3
    keys = queue.Queue()
    ok_btn, talk_btn = show.setup_buttons(keys)

    def tap(*buttons, hold=0.05):
        for b in buttons:
            b.pin.drive_low()  # pressed: the other leg is on gnd
        time.sleep(hold)
        for b in buttons:
            b.pin.drive_high()
        time.sleep(0.1)
        out = []
        while not keys.empty():
            out.append(keys.get())
        return out

    assert tap(ok_btn) == ["ok"] and tap(talk_btn) == ["talk"]
    assert tap(ok_btn, hold=0.5) == ["ok"], "black held alone no longer sends"
    assert tap(ok_btn, talk_btn, hold=0.6) == ["send"], "both held: send once, the two releases do nothing"
    assert tap(ok_btn, talk_btn, hold=0.1) == [], "both let go too soon: nothing, not a save or a discard"
    assert tap(talk_btn) == ["talk"], "and the next press works again"
    print("ok")


if __name__ == "__main__":
    main()
