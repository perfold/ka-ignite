"""
- smallest check of outputs/: demo notes -> notes waiting for a summary -> the day's report (html, pdf, csv),
  to-do due dates, calendar entries and mail drafts
- the language model itself isn't run here, only what comes before and after it
- temporary database and folders, never touches data/
- run from the repo root: uv run python -m outputs.test_outputs
"""

import tempfile
from pathlib import Path

import shared.db

tmp = Path(tempfile.mkdtemp())
shared.db.DB_PATH = tmp / "notes.db"  # connect() reads it on every call

from outputs import fake, report, summarize  # noqa: E402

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
html, pdf, orders_csv = report.write(day, out=tmp / "reports")
page = html.read_text()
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

assert fake.remove() == 9 and not list(summarize.NOTES.glob("demo-*"))
print("ok")
