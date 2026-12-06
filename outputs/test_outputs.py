"""
- smallest check of outputs/: demo notes -> notes waiting for a summary -> the day's report (html, pdf, csv),
  to-do due dates, calendar entries and mail drafts, the bluetooth push against a pretend d-bus connection
- the language model itself isn't run here, only what comes before and after it
- temporary database and folders, never touches data/
- run from the repo root: uv run python -m outputs.test_outputs
"""

import contextlib
import os
import tempfile
from collections import deque
from pathlib import Path

from jeepney import DBusAddress, HeaderFields, new_error, new_method_return, new_signal
from openpyxl import load_workbook

import shared.db

tmp = Path(tempfile.mkdtemp())
shared.db.DB_PATH = tmp / "notes.db"  # connect() reads it on every call

from outputs import fake, receive, report, send, sheets, summarize  # noqa: E402

summarize.NOTES = tmp / "notes"

assert fake.add() == 9
conn = shared.db.connect()
assert summarize.waiting(conn) == [], "demo notes come with their summaries"
with conn:
    conn.execute("INSERT INTO records (id, note_id, type, transcript, created_at) VALUES ('n-1', 'n', 'unknown', 'hi', '2000-01-01T08:00:00')")
assert [(note_id, transcript) for note_id, transcript, _ in summarize.waiting(conn)] == [("n", "hi")]

# short notes: summed up from their records, no model needed, nothing made up
recs = [{"type": "material", "item": "wall plugs", "quantity": 10, "unit": "pcs", "hours": None, "description": None},
        {"type": "issue", "item": None, "quantity": None, "unit": None, "hours": None,
         "description": "kitchen outlet broken, replace next week"}]
short, ms = summarize.summarize(None, None, "need ten wall plugs. kitchen olive broken, replays next week", recs)
assert ms == 0 and short["screen"] == ["10 pcs wall plugs", "kitchen outlet broken, replace next week"], short
assert short["todos"] == [{"text": "order 10 pcs wall plugs", "due": "next week"},
                          {"text": "kitchen outlet broken, replace next week", "due": "next week"}], short["todos"]
assert [t["topic"] for t in short["topics"]] == ["material", "problem"]
unread = summarize.from_records("uh the thing at the yard", [{"type": "unknown"}])
assert unread["summary"] == "uh the thing at the yard" and unread["todos"] == []

c = summarize.clean({"summary": " Two  BOXES ", "screen": ["a very long point for the screen, longer than forty", " "],
                     "topics": [{"topic": "empty", "points": []}, "junk"],
                     "todos": ["Call Bob", {"text": "fix it", "due": "someday"}, {"text": "ring", "due": "tomorrow"}]})
assert c == {"summary": "two boxes", "screen": ["a very long point for the screen…"], "topics": [],
             "todos": [{"text": "call bob", "due": "none"}, {"text": "fix it", "due": "none"},
                       {"text": "ring", "due": "tomorrow"}]}, c

wed, fri = "2026-12-02", "2026-12-04"
assert [str(report.due_date(wed, d)) for d in summarize.DUE] == [
    "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-03"]
assert str(report.due_date(fri, "none")) == "2026-12-07", "nothing said: next working day"
cal = report.ics([{"key": "n:0", "text": "call müller, today; a " + "long " * 30, "context": "x\ny", "date": wed}]).decode()
assert "DTSTART:20261202T080000" in cal and "SUMMARY:call müller\\, today\\; a" in cal and "DESCRIPTION:x\\ny" in cal
assert all(len(line.encode()) <= 75 for line in cal.split("\r\n")) and "\r\n " in cal, "long lines folded"
assert [report.kind(x) for x in ("order screws", "tell the boss", "text bob", "call the plumber", "")] == [
    "mail", "message", "message", "reminder", "reminder"]
note = {"id": "n", "time": "10:00", "job": None, "summary": "leak", "transcript": "", "todos": [{"text": "tell bob", "due": "none"}]}
[msg] = report.todo_list(wed, [note])
assert msg["sms"] == "sms:&body=Tell%20bob.%20From%20the%20voice%20note%20at%2010%3A00%3A%20leak" and msg["dom"] == 3, msg


day = report.latest_day()
html, pdf, orders_csv, *xlsx = report.write(day, out=tmp / "reports")
page = html.read_text()

# the excel reports: one per kind of record, every confirmed record of that kind, in the same standard layout
assert [p.name for p in xlsx] == [f"orders-{day}.xlsx", f"timesheet-{day}.xlsx", f"problems-{day}.xlsx"]
kept = report.confirmed(day)
for path, kind, title in zip(xlsx, ("material", "time", "issue"), ("material order list", "timesheet", "problem log")):
    ws = load_workbook(path).active
    assert ws["A1"].value == title and ws["B6"].value == path.stem and ws.print_title_rows == "$8:$8", path.name
    table = [row for row in ws.iter_rows(min_row=sheets.TABLE_ROW + 1, values_only=True) if isinstance(row[0], int)]
    assert len(table) == sum(r["type"] == kind for r in kept) > 0, (path.name, table)
ts = load_workbook(xlsx[1]).active
total = next(row for row in ts.iter_rows(values_only=True) if "total" in row)
assert total[4] == f"=SUM(E{sheets.TABLE_ROW + 1}:E{sheets.TABLE_ROW + 2})", total
assert page.count("data:application/vnd.openxmlformats-officedocument.spreadsheetml.sheet;base64,") == 3
assert "ferrofluid" not in page and "data-replay" not in page, "no animation in the laptop view"
assert page.count('class="mindmap"') == 4 and "call the plumber about the drain" in page and "data:application/pdf;base64," in page
# order -> mail draft, the rest -> reminder (calendar entry), plus one calendar file with all of them
assert page.count('href="data:text/calendar;base64,') == 3 + 1 and page.count('href="mailto:?subject=order%20') == 2
assert page.count('<dialog class="sheet" id="todo-') == 6 and page.count('href="sms:&amp;body=I%20come%20on%20tuesday."') == 1
assert page.count('href="https://maps.apple.com/?q=Kaiserstra%C3%9Fe%2012%2C%2076131%20Karlsruhe"') == 4, "every miller note links its site"
assert "yard" not in page, "pending notes stay out of the report"
assert pdf.stat().st_size > 1000
assert orders_csv.read_text(encoding="utf-8-sig").splitlines()[1:] == ["tile adhesive;3;bag;miller", "wood screws 6x60;2;box;miller"]
assert report.totals(report.confirmed(day)) == {"hours": "4.5", "materials": 2, "issues": 2}

report.FONTS = {False: [], True: []}  # the pi has no fonts yet: built-in font, "ü" or "→" must not crash it
with conn:
    conn.execute("UPDATE records SET job = 'müller → bad' WHERE job = 'miller'")
assert report.write(day, out=tmp / "plain")[1].stat().st_size > 1000

# a record the worker discarded stays out of the notes and to-dos, though the note's saved summary (written
# before review) still mentions it
with conn:
    conn.executemany(
        "INSERT INTO records (id, note_id, type, item, quantity, unit, description, transcript, status, created_at)"
        " VALUES (?, 'r', ?, ?, ?, ?, ?, 'two boxes of screws and the wife of natalia', ?, '2026-11-30T09:00:00')",
        [("r-1", "material", "screws", 2, "box", None, "confirmed"),
         ("r-2", "issue", None, None, None, "wife of natalia finished", "rejected")])
both = [dict(r) for r in conn.execute("SELECT * FROM records WHERE note_id = 'r' ORDER BY id")]
summarize.save("r", summarize.from_records(both[0]["transcript"], both))  # as the summarizer wrote it before review
kept = report.confirmed("2026-11-30")
assert "natalia" in report.notes(kept)[0]["summary"], "the saved summary still has it"
[n] = report.notes(kept, report.discarded("2026-11-30"))
assert n["summary"] == "2 box screws." and n["todos"] == [{"text": "order 2 box screws", "due": "none"}], n
r_files = report.write("2026-11-30", out=tmp / "discarded")
assert r_files[0].read_text().count('<dialog class="sheet" id="todo-') == 1, "only the kept record's to-do in the laptop view"
problems = [c for row in load_workbook(r_files[5]).active.iter_rows(values_only=True) for c in row if c]
assert "none" in problems and not any("natalia" in str(c) for c in problems), "the discarded problem isn't logged"

assert fake.remove() == 9 and not list(summarize.NOTES.glob("demo-*"))

# bluetooth push, with a pretend d-bus connection that answers like obexd: the transfer ends as a signal
T = "/org/bluez/obex/client/session0/transfer0"


def change(path, status):  # obexd's signal that a transfer's status changed
    return new_signal(DBusAddress(path, interface="org.freedesktop.DBus.Properties"), "PropertiesChanged",
                      "sa{sv}as", ("org.bluez.obex.Transfer1", {"Status": ("s", status)}, []))


class FakeBus:
    def __init__(self, end, fail=None):
        self.end, self.fail, self.calls, self.signals = end, fail, [], deque()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def send_and_get_reply(self, msg, timeout=None):
        method = msg.header.fields[HeaderFields.member]
        self.calls.append(method)
        if method == self.fail:
            return new_error(msg, "org.bluez.obex.Error.Failed", "s", ("Unable to connect: Host is down",))
        if method == "CreateSession":
            return new_method_return(msg, "o", ("/org/bluez/obex/client/session0",))
        if method == "SendFile":  # another transfer's end, then ours: active, and its end unless the laptop is silent
            self.signals += [change(T + "0", "complete"), change(T, "active")] + ([change(T, self.end)] if self.end else [])
            return new_method_return(msg, "oa{sv}", (T, {}))
        return new_method_return(msg)

    def filter(self, rule):
        return contextlib.nullcontext(self.signals)

    def recv_until_filtered(self, queue, timeout=None):
        if not queue:
            raise TimeoutError
        return queue.popleft()


assert send.finished(change(T, "complete"), T) == "complete" and send.finished(change(T, "active"), T) is None
assert send.finished(change(T + "0", "complete"), T) is None, "transfer10 is not transfer1"
assert send.why("org.freedesktop.DBus.Error.ServiceUnknown: The name org.bluez.obex was not provided by any .service files")[0] == "obexd missing"
assert send.why("org.bluez.obex.Error.Failed: Host is down")[0] == "laptop not found" and send.why("")[0] == "not sent"
send.TIMEOUT = 2
for end in ("complete", "error", None):
    bus = FakeBus(end)
    try:
        send.push(tmp / "x.html", "10:9F:41:B0:5B:E2", connect=lambda: bus)
        result = "complete"
    except send.SendError as e:
        result = e.args[0]
    assert result == {"complete": "complete", "error": "laptop said no", None: "no answer"}[end], (end, result)
    assert bus.calls == ["AddMatch", "CreateSession", "SendFile", "RemoveSession"], "one connection, session closed"
bus = FakeBus("complete", fail="CreateSession")
try:
    send.push(tmp / "x.html", "10:9F:41:B0:5B:E2", connect=lambda: bus)
    raise AssertionError("a laptop that's off must fail")
except send.SendError as e:
    assert e.args[0] == "laptop not found" and "SendFile" not in bus.calls, (e.args, bus.calls)

# the laptop receiver opens a report once it has finished arriving, only once, and again if it's sent again
incoming = tmp / "incoming"
incoming.mkdir()
seen = {}
arrived = incoming / "takt-2026-12-06.html"
arrived.write_text("x")
now = arrived.stat().st_mtime
assert receive.new_reports(incoming, seen, now + 0.2) == [], "still arriving: not yet"
assert receive.new_reports(incoming, seen, now + 2) == [arrived] and receive.new_reports(incoming, seen, now + 3) == []
os.utime(arrived, (now + 10, now + 10))  # the same report, sent again later
assert receive.new_reports(incoming, seen, now + 12) == [arrived], "a report sent again opens again"
print("ok")
