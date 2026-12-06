"""
- the day's business reports as excel files, one per kind of record, in a standard layout:
  - orders-<day>.xlsx: material order list, every material the worker confirmed, numbered, to order from
  - timesheet-<day>.xlsx: every time record with its task and hours, the day's total, lines to sign
  - problems-<day>.xlsx: problem log, every problem with its job, when it's due, and its status
- the same layout in each: title, header block (company, worker, date, report number), a numbered table with
  borders and a shaded header row, totals where they add up, a4 print setup with the header row on every page
- reads only the confirmed rows outputs/report.py passes in, so a discarded record never shows up here
- written by outputs/report.py next to the pdf, and carried inside the laptop view
"""

from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from outputs.summarize import due_in

TABLE_ROW = 8  # the table's header row: title on row 1, the header block on rows 3 to 6
LINE = Side(style="thin", color="999999")
BOX = Border(left=LINE, right=LINE, top=LINE, bottom=LINE)
SHADE = PatternFill("solid", fgColor="E6E6E6")
GREY = Font(color="666666")
MAIN = 4  # every table's 4th column holds the item, task or problem: "none" goes there when the day has none
FOOT = "made from voice notes the worker recorded and confirmed on the device. processed offline on the device."


# one report: columns are (name, width, number format or None), rows are lists of values in that order
def sheet(path: Path, title: str, day: str, company: str, worker: str, columns, rows, total_col=None, sign=False):
    wb = Workbook()
    ws = wb.active
    ws.title = title
    ws["A1"] = title
    ws["A1"].font = Font(size=16, bold=True)
    for r, (key, value) in enumerate((("company", company), ("worker", worker), ("date", date.fromisoformat(day)),
                                      ("report no.", path.stem)), start=3):
        ws.cell(r, 1, key).font = GREY
        ws.cell(r, 2, value).alignment = Alignment(horizontal="left")
    ws.cell(5, 2).number_format = "yyyy-mm-dd"

    for c, (name, width, _fmt) in enumerate(columns, start=1):
        cell = ws.cell(TABLE_ROW, c, name)
        cell.font, cell.fill, cell.border = Font(bold=True), SHADE, BOX
        ws.column_dimensions[get_column_letter(c)].width = width
    if not rows:
        rows = [[None] * (MAIN - 1) + ["none"] + [None] * (len(columns) - MAIN)]
    for r, values in enumerate(rows, start=TABLE_ROW + 1):
        for c, (value, (_name, _width, fmt)) in enumerate(zip(values, columns), start=1):
            cell = ws.cell(r, c, value)
            cell.border, cell.alignment = BOX, Alignment(vertical="top", wrap_text=True)
            if fmt:
                cell.number_format = fmt
    last = TABLE_ROW + len(rows)

    end = last
    if total_col:  # a sum excel keeps up to date if someone corrects a line
        end = last + 1
        letter = get_column_letter(total_col)
        ws.cell(end, total_col - 1, "total").font = Font(bold=True)
        cell = ws.cell(end, total_col, f"=SUM({letter}{TABLE_ROW + 1}:{letter}{last})")
        cell.font, cell.border, cell.number_format = Font(bold=True), BOX, columns[total_col - 1][2] or "General"
    if sign:  # signature lines, like on a paper timesheet: a line over the cells, the label under it
        for first, stop, who in ((1, MAIN - 1, "worker: date, signature"), (MAIN, len(columns), "customer: date, signature")):
            for c in range(first, stop + 1):
                ws.cell(end + 4, c).border = Border(top=Side(style="thin", color="000000"))
            ws.cell(end + 4, first, who).font = GREY
    ws.cell(end + (7 if sign else 2), 1, FOOT).font = Font(italic=True, size=8, color="666666")

    ws.freeze_panes = f"A{TABLE_ROW + 1}"
    ws.print_title_rows = f"{TABLE_ROW}:{TABLE_ROW}"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0  # one page wide, as many pages long as it needs
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    wb.save(path)
    return path


# the day's three reports from its confirmed rows (oldest first). returns their paths
def write(day: str, rows, folder: Path, company: str, worker: str) -> list[Path]:
    def when(r):
        return r["created_at"][11:16]

    def job(r):
        return r["job"] or "-"

    materials = [r for r in rows if r["type"] == "material"]
    times = [r for r in rows if r["type"] == "time"]
    issues = [r for r in rows if r["type"] == "issue"]
    return [
        sheet(folder / f"orders-{day}.xlsx", "material order list", day, company, worker,
              [("pos.", 6, None), ("time", 8, None), ("job", 16, None), ("item", 38, None),
               ("quantity", 10, "General"), ("unit", 8, None)],
              [[i, when(r), job(r), r["item"], r["quantity"], r["unit"] or "pcs"] for i, r in enumerate(materials, 1)]),
        sheet(folder / f"timesheet-{day}.xlsx", "timesheet", day, company, worker,
              [("pos.", 6, None), ("time", 8, None), ("job", 16, None), ("task", 46, None), ("hours", 9, "0.0#")],
              [[i, when(r), job(r), r["description"], r["hours"]] for i, r in enumerate(times, 1)],
              total_col=5, sign=True),
        sheet(folder / f"problems-{day}.xlsx", "problem log", day, company, worker,
              [("no.", 6, None), ("time", 8, None), ("job", 16, None), ("problem", 48, None), ("due", 12, None),
               ("status", 10, None)],
              [[i, when(r), job(r), r["description"],
                due_in(r["description"]) if due_in(r["description"]) != "none" else "-", "open"]
               for i, r in enumerate(issues, 1)]),
    ]
