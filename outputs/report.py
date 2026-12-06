"""
- the day's report from confirmed records, six files in data/reports/<day>/:
  - takt-<day>.html: the laptop view, laid out like the pocket app: notes by day (search, filter by job),
    a note's summary, records, action items, calendar events, mind map and transcript, the to-dos by due day,
    and the report. one file that opens offline with the pdf, the csv and the excel reports inside it, so one
    file over bluetooth is enough. a to-do opens as a sheet: an e-mail draft (order, send, ask ...) for the
    laptop's mail app, a text for the messages app (tell, text ...), or a reminder (an .ics calendar entry with
    an alert on its due day), and mark as done. each note shows how long the device took for it
  - report-<day>.pdf: work report with hours, materials, problems and note summaries, for the customer to sign
  - orders-<day>.csv: materials to order, summed per item, unit and job
  - orders-, timesheet- and problems-<day>.xlsx: business reports in a standard layout (outputs/sheets.py)
- reads only confirmed rows (AGENTS.md) and the note summaries outputs/summarize.py wrote
- run from the repo root: uv run python -m outputs.report [yyyy-mm-dd]   (default: latest day with confirmed rows)
"""

import base64
import csv
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlencode

from fpdf import FPDF
from jinja2 import Environment, FileSystemLoader

from outputs import sheets
from outputs.summarize import clean, from_records, label, load as summary_of
from shared.db import connect

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "reports"
COMPANY, WORKER = "demo handwerk gmbh", "max muster"  # demo values, change for a real company
SITES = {"miller": "Kaiserstraße 12, 76131 Karlsruhe",  # where each job is: demo values (kit buildings)
         "schmidt": "Hermann-von-Helmholtz-Platz 1, 76344 Eggenstein-Leopoldshafen"}
TODO_AT = "0800"  # calendar entries start at 08:00 on their due day, with an alert
MAIL_VERBS = {"order", "send", "email", "e-mail", "write", "ask"}
MESSAGE_VERBS = {"tell", "inform", "message", "text"}  # a text in the messages app. anything else: a reminder
FONTS = {  # first file that exists wins: macos while developing, dejavu on the pi (sudo apt install fonts-dejavu-core)
    False: ["/System/Library/Fonts/Supplemental/Arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"],
    True: ["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
}


def font(bold=False):
    return next((path for path in FONTS[bold] if Path(path).exists()), None)


# 3.5 -> "3.5", 15.0 -> "15", None -> ""
def num(value):
    return f"{value:g}" if isinstance(value, (int, float)) else ""


def confirmed(day):
    conn = connect()
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM records WHERE status = 'confirmed' AND date(created_at) = ? ORDER BY created_at, id", (day,))]
    conn.close()
    return rows


# notes the worker discarded a record from: their saved summary was written before review and still mentions it
def discarded(day):
    conn = connect()
    ids = {r[0] for r in conn.execute(
        "SELECT DISTINCT note_id FROM records WHERE status = 'rejected' AND date(created_at) = ?", (day,))}
    conn.close()
    return ids


def latest_day():
    conn = connect()
    day = conn.execute("SELECT max(date(created_at)) FROM records WHERE status = 'confirmed'").fetchone()[0]
    conn.close()
    return day


# materials summed per item, unit and job, item names compared case-insensitively
def orders(rows):
    total, names = defaultdict(float), {}
    for r in rows:
        if r["type"] == "material" and r["item"] and r["quantity"] is not None:
            key = (r["item"].strip().lower(), r["unit"] or "", r["job"] or "")
            names.setdefault(key, r["item"].strip())
            total[key] += r["quantity"]
    return [(names[k], total[k], k[1], k[2]) for k in sorted(total)]


def totals(rows):
    return {
        "hours": num(sum(r["hours"] or 0 for r in rows if r["type"] == "time")),
        "materials": len(orders(rows)),
        "issues": sum(r["type"] == "issue" for r in rows),
    }


def curve(x1, y1, x2, y2):
    mid = (x1 + x2) / 2
    return f"M{x1:.0f},{y1:.0f} C{mid:.0f},{y1:.0f} {mid:.0f},{y2:.0f} {x2:.0f},{y2:.0f}"


# mind map laid out left to right: root, topics, points. returns what laptop.html draws as svg
def mindmap(root, topics):
    row, gap, pad = 28, 10, 36

    def box(text):  # rough width at 13 px bold, enough for the pill behind the text
        return 22 + 7.5 * len(text)

    x_topic = box(root) + pad
    x_point = x_topic + max(box(t["topic"]) for t in topics) + pad
    nodes, links, topic_ys, y = [], [], [], 0
    for t in topics:
        ys = [y + row * (i + 0.5) for i in range(len(t["points"]))]
        y += row * len(t["points"]) + gap
        ty = (ys[0] + ys[-1]) / 2
        topic_ys.append(ty)
        nodes.append({"kind": "topic", "x": x_topic, "y": ty, "w": box(t["topic"]), "text": t["topic"]})
        for py, point in zip(ys, t["points"]):
            nodes.append({"kind": "point", "x": x_point, "y": py, "w": 14 + 7 * len(point), "text": point})
            links.append(curve(x_topic + box(t["topic"]), ty, x_point, py))
    height = y - gap
    nodes.insert(0, {"kind": "root", "x": 0, "y": height / 2, "w": box(root), "text": root})
    links += [curve(box(root), height / 2, x_topic, ty) for ty in topic_ys]
    return {"w": round(max(n["x"] + n["w"] for n in nodes)) + 4, "h": round(height), "nodes": nodes, "links": links}


# confirmed rows grouped by note, with the note's summary, to-dos and mind map
def notes(rows, rebuild=()):
    grouped = defaultdict(list)
    for r in rows:
        grouped[r["note_id"]].append(r)
    out = []
    for note_id, recs in grouped.items():
        s = clean(summary_of(note_id) or {})
        if note_id in rebuild:  # something was discarded: only what the worker kept, rebuilt from the records
            s = from_records(recs[0]["transcript"], recs)
        time, job = recs[0]["created_at"][11:16], next((r["job"] for r in recs if r["job"]), None)
        first = next((label(r) for r in recs if r["type"] != "unknown"), recs[0]["transcript"])
        out.append({
            "id": note_id, "time": time, "job": job, "transcript": recs[0]["transcript"], "address": SITES.get(job),
            "maps": "https://maps.apple.com/?q=" + quote(SITES[job]) if job in SITES else None,
            "title": first if len(first) <= 60 else first[:59].rsplit(" ", 1)[0] + "…",
            "summary": s.get("summary"), "todos": s.get("todos", []),
            "bullets": [b.strip() + "." for b in (s.get("summary") or "").rstrip(".").split(". ") if b.strip()],
            "map": mindmap(job or f"note {time}", s["topics"]) if s.get("topics") else None,
            "records": [{"type": r["type"], "text": label(r)} for r in recs],
            # what the device did, with its measured times (none for demo notes): the laptop view replays it
            "steps": [["speech to text", recs[0]["asr_ms"]], ["finding the records", recs[0]["llm_ms"]],
                      ["writing the summary", None]],
        })
    return out


class PDF(FPDF):
    def normalize_text(self, text):  # built-in font (no ttf on the device): a letter it can't show becomes "?"
        if not self.is_ttf_font:
            text = text.encode(self.core_fonts_encoding, "replace").decode(self.core_fonts_encoding)
        return super().normalize_text(text)


def pdf_report(day, rows, day_notes, path):
    p = PDF()
    family = "body" if font() and font(True) else "helvetica"  # helvetica is built in: works without any font file
    if family == "body":
        p.add_font("body", "", font())
        p.add_font("body", "B", font(True))
    p.add_page()
    p.set_font(family, "B", 20)
    p.cell(0, 10, "daily work report", new_x="LMARGIN", new_y="NEXT")
    p.set_font(family, "", 10)
    jobs = ", ".join(sorted({r["job"] for r in rows if r["job"]})) or "-"
    for key, value in (("date", day), ("company", COMPANY), ("worker", WORKER), ("jobs", jobs)):
        p.cell(25, 6, key)
        p.cell(0, 6, value, new_x="LMARGIN", new_y="NEXT")

    def heading(text):
        p.ln(5)
        p.set_font(family, "B", 13)
        p.cell(0, 8, text, new_x="LMARGIN", new_y="NEXT")
        p.set_font(family, "", 10)

    def table(head, body, widths, align):
        with p.table(col_widths=widths, text_align=align, line_height=7) as t:
            for data_row in [head, *body]:
                row = t.row()
                for cell in data_row:
                    row.cell(cell)

    def line(text):
        p.multi_cell(0, 6, text, align="L", new_x="LMARGIN", new_y="NEXT")

    hours = [r for r in rows if r["type"] == "time"]
    heading("hours")
    table(("time", "job", "task", "hours"),
          [(r["created_at"][11:16], r["job"] or "-", r["description"] or "", num(r["hours"])) for r in hours]
          + [("", "", "total", num(sum(r["hours"] or 0 for r in hours)))],
          (18, 40, 112, 20), ("LEFT", "LEFT", "LEFT", "RIGHT"))

    heading("materials")
    materials = orders(rows)
    if materials:
        table(("item", "qty", "unit", "job"), [(i, num(q), u, j or "-") for i, q, u, j in materials],
              (100, 20, 25, 45), ("LEFT", "RIGHT", "LEFT", "LEFT"))
    else:
        line("none")

    heading("problems")
    issues = [r for r in rows if r["type"] == "issue"]
    for r in issues:
        line(f'{r["created_at"][11:16]}   {r["description"] or ""} ({r["job"] or "-"})')
    if not issues:
        line("none")

    heading("notes")
    for n in day_notes:
        line(f'{n["time"]}   {n["summary"] or n["transcript"]}')
    todos = [f'{n["time"]}   {t["text"]}' + (f' ({t["due"]})' if t["due"] != "none" else "")
             for n in day_notes for t in n["todos"]]
    if todos:
        heading("to-dos")
        for t in todos:
            line(t)

    p.ln(22)
    y = p.get_y()
    for x, text in ((10, "customer: date, signature"), (110, "worker: date, signature")):
        p.line(x, y, x + 85, y)
        p.set_xy(x, y + 1)
        p.cell(85, 5, text)
    p.set_y(-25)
    p.set_font(family, "", 8)
    p.cell(0, 5, "made from voice notes the worker recorded and confirmed on the device. processed offline on the device.")
    p.output(str(path))


# the day a to-do is due, counted from the report's day
def due_date(day, due):
    d = date.fromisoformat(day)
    if due == "today":
        return d
    if due == "tomorrow":
        return d + timedelta(days=1)
    if due == "this week":
        return d + timedelta(days=max(0, 4 - d.weekday()))  # friday, or the day itself at the weekend
    if due == "next week":
        return d + timedelta(days=7 - d.weekday())  # monday
    return d + timedelta(days={4: 3, 5: 2}.get(d.weekday(), 1))  # none said: next working day


def ics_line(line):  # calendar file rule: a line over 75 bytes goes on in the next line, after a space
    out, cur = [], ""
    for ch in line:
        if len((cur + ch).encode()) > 74:
            out.append(cur)
            cur = " "
        cur += ch
    return "\r\n".join(out + [cur])


def ics_text(s):
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


# one calendar file, an entry with an alert per to-do. apple calendar, outlook and google calendar import it
def ics(todos):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//takt//daily report//EN"]
    for t in todos:
        start = t["date"].replace("-", "") + "T" + TODO_AT + "00"  # no time zone: 08:00 wherever the laptop is
        lines += ["BEGIN:VEVENT", f'UID:{t["key"]}@takt', f"DTSTAMP:{stamp}", f"DTSTART:{start}", "DURATION:PT15M",
                  f'SUMMARY:{ics_text(t["text"])}', f'DESCRIPTION:{ics_text(t["context"])}',
                  "BEGIN:VALARM", "ACTION:DISPLAY", f'DESCRIPTION:{ics_text(t["text"])}', "TRIGGER:PT0S", "END:VALARM",
                  "END:VEVENT"]
    return "".join(ics_line(line) + "\r\n" for line in lines + ["END:VCALENDAR"]).encode()


def kind(text):
    verb = (text.split() or [""])[0]
    return "mail" if verb in MAIL_VERBS else "message" if verb in MESSAGE_VERBS else "reminder"


# the day's to-dos: due date, and either a mail draft or a reminder (calendar entry). each note gets its own in "tasks"
def todo_list(day, day_notes):
    todos = []
    for n in day_notes:
        n["tasks"] = []
        for i, t in enumerate(n["todos"]):
            due = due_date(day, t["due"])
            context = f'from the voice note at {n["time"]}' + (f' ({n["job"]})' if n["job"] else "")
            context += f': {n["summary"] or n["transcript"]}'
            text = t["text"]
            todo = {"key": f'{n["id"]}:{i}', "index": len(todos), "text": text, "time": n["time"], "job": n["job"],
                    "context": context, "date": due.isoformat(), "due": t["due"],
                    "kind": kind(text), "dow": f"{due:%a}".lower(), "dom": due.day,
                    "chip": f"{due:%a}, {due:%b} {due.day}".lower(), "group": f"{due:%A}, {due:%b} {due.day}".lower()}
            if todo["kind"] == "mail":
                todo["body"] = f"Hello,\n\n{text[0].upper() + text[1:]}.\n\n{context[0].upper() + context[1:]}\n\nBest regards\n{WORKER.title()}"
                todo["mail"] = "mailto:?" + urlencode({"subject": text, "body": todo["body"]}, quote_via=quote)
            elif todo["kind"] == "message":
                # "text mrs miller that i come on tuesday" -> "I come on tuesday." anything else: the to-do and its note
                said = text.split(" that ", 1)[1] if " that " in text else None
                todo["body"] = f"{said[0].upper() + said[1:]}." if said else f"{text[0].upper() + text[1:]}. {context[0].upper() + context[1:]}"
                todo["sms"] = "sms:&body=" + quote(todo["body"])  # opens the messages app with the text in it
            else:
                todo["ics"] = base64.b64encode(ics([todo])).decode()
            todos.append(todo)
            n["tasks"].append(todo)
    return todos


# to-dos by due day, earliest first: [(day label, [to-dos])]
def by_day(todos):
    groups = defaultdict(list)
    for t in sorted(todos, key=lambda t: (t["date"], t["time"])):
        groups[t["group"]].append(t)
    return list(groups.items())


def attach(path):
    return {"name": path.name, "data": base64.b64encode(path.read_bytes()).decode()}


def laptop_view(day, rows, day_notes, pdf, orders_csv, xlsx=()):
    env = Environment(loader=FileSystemLoader(Path(__file__).parent), autoescape=True)
    todos = todo_list(day, day_notes)
    d = date.fromisoformat(day)
    return env.get_template("laptop.html").render(
        day=day, cal=(f"{d:%a}".lower(), d.day), day_label=f"{d:%A}, {d:%b} {d.day} '{d:%y}".lower(), date_label=f"{d.day} {d:%b} {d.year}".lower(),
        company=COMPANY, worker=WORKER, initials="".join(w[0] for w in WORKER.split()[:2]).upper(),
        totals=totals(rows), notes=day_notes, todos=todos, todo_days=by_day(todos),
        jobs=sorted({n["job"] for n in day_notes if n["job"]}),
        pdf=attach(pdf), csv=attach(orders_csv), all_ics=base64.b64encode(ics(todos)).decode(),
        sheets=[(attach(p), title, about) for p, (title, about) in zip(xlsx, SHEETS)])


# the excel reports' links in the laptop view, in the order sheets.write returns them
SHEETS = [("material order list", "every material, numbered, to order from the supplier"),
          ("timesheet", "hours per task, the day's total, lines to sign"),
          ("problem log", "every problem, its job, when it's due")]


# writes the day's files and returns their paths: html, pdf, csv, then the three excel reports
def write(day=None, out=OUT):
    day = day or latest_day()
    if not day:
        raise LookupError("no confirmed records yet. confirm some on the device first")
    rows = confirmed(day)
    folder = out / day
    folder.mkdir(parents=True, exist_ok=True)
    html, pdf, orders_csv = folder / f"takt-{day}.html", folder / f"report-{day}.pdf", folder / f"orders-{day}.csv"
    day_notes = notes(rows, discarded(day))
    pdf_report(day, rows, day_notes, pdf)
    with open(orders_csv, "w", newline="", encoding="utf-8-sig") as f:  # bom + ";" so excel opens it right
        writer = csv.writer(f, delimiter=";")
        writer.writerow(("item", "quantity", "unit", "job"))
        writer.writerows((i, num(q), u, j) for i, q, u, j in orders(rows))
    xlsx = sheets.write(day, rows, folder, COMPANY, WORKER)
    html.write_text(laptop_view(day, rows, day_notes, pdf, orders_csv, xlsx), encoding="utf-8")
    return html, pdf, orders_csv, *xlsx


def main():
    try:
        for path in write(sys.argv[1] if len(sys.argv) > 1 else None):
            print(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path)
    except LookupError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
