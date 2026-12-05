"""
- tidies the records the language model returns, with plain rules wherever a rule is more reliable than the model
- sizes: writes sizes like "six by sixty" or "200 millimetre" the short way in the note before the model reads it
  (so "two boxes of six by sixty" can't become 12), and makes sure the item carries the size afterwards
- job: only from an explicit phrase ("job miller", "for the miller job"), never guessed. trades and rooms don't count
- units: one spelling per unit (metres -> m, boxes -> box), so the order list adds them up on one line
- checks: drops records with impossible values (no item, 0 or 30 hours) and repeats. if nothing is left,
  the caller saves an unknown row with the transcript, so the note isn't lost
- run the checks: uv run python -m pipeline.test_clean
"""

import re

# number words, so spoken sizes like "six by sixty" can be read
ONES = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}

# a word is a size like 6x60 or 22mm, a number like 6 or 3,5, a word (letters, may hold an apostrophe), or a × sign
WORD = re.compile(r"\d+(?:[.,]\d+)?[x×]\d+(?:[.,]\d+)?|\d+(?:[.,]\d+)?mm\b|\d+(?:[.,]\d+)?|[^\W\d_]+(?:'[^\W\d_]+)?|×")
COMPACT = re.compile(r"(\d+(?:[.,]\d+)?)[x×](\d+(?:[.,]\d+)?)")
COMPACT_MM = re.compile(r"(\d+(?:[.,]\d+)?)mm")
DIGITS = re.compile(r"\d+(?:[.,]\d+)?")
TIMES = {"x", "×", "by"}
MILLIMETRES = {"mm", "millimetre", "millimetres", "millimeter", "millimeters"}

# one spelling per unit. plurals of these are handled in normal_unit
UNITS = {
    "m": "m", "meter": "m", "metre": "m", "mtr": "m",
    "cm": "cm", "centimeter": "cm", "centimetre": "cm",
    "mm": "mm", "millimeter": "mm", "millimetre": "mm",
    "pcs": "pcs", "pc": "pcs", "piece": "pcs", "unit": "pcs", "each": "pcs", "item": "pcs", "x": "pcs",
    "box": "box", "roll": "roll", "bag": "bag", "sack": "bag", "tube": "tube", "cartridge": "tube",
    "pack": "pack", "packet": "pack", "package": "pack", "pkt": "pack",
    "l": "l", "liter": "l", "litre": "l", "ltr": "l", "kg": "kg", "kilo": "kg", "kilogram": "kg",
    "sheet": "sheet", "length": "length", "pair": "pair", "bucket": "bucket", "tin": "tin", "can": "can",
    "bottle": "bottle", "set": "set", "coil": "coil", "carton": "carton",
}

# words that sit where a customer name would ("for the plumbing job") but are trades, rooms or fillers
NOT_JOBS = {
    "plumbing", "electrical", "electric", "electrics", "tiling", "painting", "roofing", "heating", "carpentry",
    "joinery", "drywall", "flooring", "plastering", "kitchen", "bathroom", "garage", "bedroom", "office",
    "basement", "cellar", "loft", "attic", "garden", "hallway", "the", "a", "an", "this", "that", "same", "next",
    "last", "other", "new", "old", "big", "small", "whole", "current", "main", "first", "second",
    "took", "done", "finished", "complete", "completed", "started", "needs", "need", "was", "went", "will", "has",
    "had", "today", "tomorrow",  # "job done", "job took three hours" aren't names either
}
# "job miller", "job: miller" at the start of the note or of a sentence, or "... job miller" at its very end
JOB_SAID = re.compile(r"(?:^|[.,;:!?]\s*)job\s*[:,-]?\s*(?:is\s+)?([^\W\d_]+)|\bjob\s+([^\W\d_]+)\W*$")
# "for the miller job", "for the miller's job", "at the becker site"
JOB_PLACE = re.compile(r"\b(?:for|at|on|from)\s+(?:the\s+)?([^\W\d_]+)(?:'s)?\s+(?:job|site|house|project|place|flat)\b")

STOP = {"of", "the", "a", "an", "and", "for", "some", "more", "new", "with"}  # ignored when matching an item to a size


# lowercase words and numbers, punctuation dropped: "Six by sixty, please." -> ["six", "by", "sixty", "please"]
def words(text: str) -> list[str]:
    return WORD.findall((text or "").lower().replace("’", "'"))


# 6.0 -> "6", 3.5 -> "3.5"
def fmt(value: float) -> str:
    return f"{value:g}"


def to_float(digits: str) -> float:
    return float(digits.replace(",", "."))  # german speech-to-text may write 3,5


# a number starting at words[i]: "6", "sixty five", "two hundred and fifty", "three point five"
# returns (value, position after it), or None if there's no number there
def read_number(ws: list[str], i: int) -> tuple[float, int] | None:
    if i < len(ws) and DIGITS.fullmatch(ws[i]):
        return to_float(ws[i]), i + 1
    value, j = 0, i
    while j < len(ws):
        w = ws[j]
        if w in ONES or w in TENS:
            value += ONES.get(w, 0) + TENS.get(w, 0)
        elif w == "hundred" and j > i:
            value *= 100
        elif w == "and" and j > i and ws[j - 1] == "hundred" and j + 1 < len(ws) and (ws[j + 1] in ONES or ws[j + 1] in TENS):
            pass  # the "and" in "two hundred and fifty"
        else:
            break
        j += 1
    if j == i:
        return None
    if j + 1 < len(ws) and ws[j] == "point" and ws[j + 1] in ONES:  # "three point five"
        value += ONES[ws[j + 1]] / 10
        j += 2
    return value, j


# sizes in a list of words, as (size, first word, word after it): "six by sixty" -> ("6x60", 3, 6)
def find_sizes(ws: list[str]) -> list[tuple[str, int, int]]:
    found, i = [], 0
    while i < len(ws):
        compact = COMPACT.fullmatch(ws[i])
        if compact:
            found.append((f"{fmt(to_float(compact[1]))}x{fmt(to_float(compact[2]))}", i, i + 1))
            i += 1
            continue
        compact = COMPACT_MM.fullmatch(ws[i])
        if compact:
            if not (i + 1 < len(ws) and ws[i + 1] == "of"):
                found.append((f"{fmt(to_float(compact[1]))}mm", i, i + 1))
            i += 1
            continue
        first = read_number(ws, i)
        if first is None:
            i += 1
            continue
        value, j = first
        second = read_number(ws, j + 1) if j < len(ws) and ws[j] in TIMES else None
        if second:
            found.append((f"{fmt(value)}x{fmt(second[0])}", i, second[1]))
            i = second[1]
        elif j < len(ws) and ws[j] in MILLIMETRES and not (j + 1 < len(ws) and ws[j + 1] == "of"):
            found.append((f"{fmt(value)}mm", i, j + 1))  # "15 millimetres of pipe" is a length to buy, not a size
            i = j + 1
        else:
            i = j
    return found


# the note with its sizes written the short way and everything else untouched:
# "I need two boxes of six by sixty wood screws." -> "I need two boxes of 6x60 wood screws."
def compact_text(text: str) -> str:
    text = text or ""
    found = list(WORD.finditer(text.lower().replace("’", "'")))  # same length as text, so positions carry over
    out, pos = [], 0
    for size, start, end in find_sizes([match.group() for match in found]):
        out += [text[pos : found[start].start()], size]
        pos = found[end - 1].end()
    return "".join(out + [text[pos:]])


# spoken sizes inside an item written the short way: "six by sixty wood screws" -> "6x60 wood screws"
def compact_sizes(item: str) -> str:
    ws = words(item)
    sizes = find_sizes(ws)
    if not sizes:
        return item  # leave items without a size exactly as they are, hyphens and all
    out, i = [], 0
    for size, start, end in sizes:
        out += ws[i:start] + [size]
        i = end
    return " ".join(out + ws[i:])


# screws -> screw, so "screws" in the note matches "wood screw" in the item
def stem(word: str) -> str:
    return word[:-1] if word.endswith("s") and not word.endswith("ss") and len(word) > 3 else word


# make sure each material carries the size the worker said: "wood screws" + "six by sixty" -> "6x60 wood screws"
def add_sizes(records: list[dict], text: str) -> list[dict]:
    materials = [r for r in records if r["type"] == "material"]
    for r in materials:
        r["item"] = compact_sizes(r["item"])
    ws = words(text)
    for size, _start, end in find_sizes(ws):
        if any(size in words(r["item"]) for r in materials):
            continue  # the model kept it already
        after = {stem(w) for w in ws[end : end + 4]}  # the size names the item that follows it
        matches = [r for r in materials if ({stem(w) for w in words(r["item"])} - STOP) & after]
        target = matches[0] if matches else (materials[0] if len(materials) == 1 else None)
        if target:
            target["item"] = f"{size} {target['item']}"
    return records


# the job (customer or site) if the worker named one, else None. never guessed from rooms or trades
def find_job(text: str) -> str | None:
    lowered = (text or "").lower().replace("’", "'")
    for pattern in (JOB_SAID, JOB_PLACE):
        for match in pattern.finditer(lowered):
            name = next(group for group in match.groups() if group)
            name = name.removesuffix("'s")
            if name not in NOT_JOBS:
                return name
    return None


# one spelling per unit: "Metres" -> "m", "boxes" -> "box", "" -> "pcs"
def normal_unit(unit: str | None) -> str:
    u = clean_text(unit)
    for candidate in (u, u.removesuffix("es"), u.removesuffix("s")):
        if candidate in UNITS:
            return UNITS[candidate]
    if u.endswith("s") and not u.endswith("ss") and len(u) > 3:
        return u[:-1]  # unknown plural: "planks" -> "plank"
    return u or "pcs"


# lowercase, single spaces, no full stop at the end
def clean_text(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip().rstrip(".").strip().lower()


def is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


# false for records no worker could have meant
def valid(r: dict) -> bool:
    if r["type"] == "material":
        return bool(r.get("item")) and is_number(r.get("quantity")) and 0 < r["quantity"] <= 10000
    if r["type"] == "time":
        return is_number(r.get("hours")) and 0 < r["hours"] <= 24 and bool(r.get("description"))
    if r["type"] == "issue":
        return bool(r.get("description"))
    return False


# all the rules on one note's records. text is what speech-to-text heard, keyword and all
def tidy(records: list[dict], text: str) -> list[dict]:
    out = []
    for record in records:
        r = dict(record)  # the caller's dicts stay untouched
        for field in ("item", "description"):
            if field in r:
                r[field] = clean_text(r[field])
        if r["type"] == "material":
            r["unit"] = normal_unit(r.get("unit"))
        out.append(r)
    out = [r for r in add_sizes(out, text) if valid(r)]
    unique = []
    for r in out:
        if r not in unique:  # the model sometimes writes the same record twice
            unique.append(r)
    job = find_job(text)
    for r in unique:
        r["job"] = job  # one job per note
    return unique
