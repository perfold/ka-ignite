"""
- adds demo notes to data/notes.db plus their summaries in data/notes/, to build and show outputs/ without
  the pipeline or the language model
- based on the team's test voice notes, plus one longer site walk with several topics for the mind map
- demo note ids start with "demo-". running it again resets them, --remove deletes them
- run from the repo root: uv run python -m outputs.fake [--remove]
"""

import sys
from datetime import date

from outputs import summarize
from shared.db import connect


def summary(text, screen, topics, todos):
    return {"summary": text, "screen": screen, "topics": [{"topic": t, "points": p} for t, p in topics],
            "todos": [{"text": t, "due": due} for t, due in todos]}


# (time, transcript, status, records, summary)   record: (type, item, quantity, unit, hours, description, job)
NOTES = [
    ("08:12", "I need two boxes of 6x60 wood screws for the miller's job.", "confirmed",
     [("material", "wood screws 6x60", 2, "box", None, None, "miller")],
     summary("2 boxes of 6x60 wood screws needed for the miller job.", ["2 box screws 6x60"],
             [("material", ["wood screws 6x60, 2 boxes", "for the miller job"])], [("order 2 boxes of 6x60 wood screws", "none")])),
    ("09:30", "Walked through the bathroom with Mrs Miller. Took about an hour. Behind the old tiles there's water "
     "damage on the outside wall, that has to dry before we tile. She wants the grey tiles after all, not the white "
     "ones. We need three bags of tile adhesive and I have to call the plumber about the drain.", "confirmed",
     [("time", None, None, None, 1, "site walk with the customer", "miller"),
      ("issue", None, None, None, None, "water damage behind the old tiles, must dry before tiling", "miller"),
      ("material", "tile adhesive", 3, "bag", None, None, "miller")],
     summary("site walk at miller, about 1 hour. water damage behind the old tiles has to dry before tiling. "
             "the customer now wants the grey tiles. 3 bags of tile adhesive needed.",
             ["walk 1 h", "water damage", "grey tiles", "3 bags adhesive"],
             [("site walk", ["bathroom with the customer", "about 1 hour"]),
              ("problem", ["water damage on the outside wall", "must dry before tiling"]),
              ("customer", ["grey tiles, not white"]),
              ("material", ["3 bags of tile adhesive"])],
             [("order 3 bags of tile adhesive", "none"), ("call the plumber about the drain", "today"),
              ("switch the tile order to grey", "none")])),
    ("11:47", "Bathroom wall telling done took three and a half hours.", "confirmed",
     [("time", None, None, None, 3.5, "bathroom wall tiling", "miller")],
     summary("bathroom wall tiling done in 3.5 hours.", ["tiling done 3.5 h"],
             [("work done", ["bathroom wall tiling", "3.5 hours"])], [])),
    ("12:05", "Kitchen outlet is broken. Customer wants it replaced next week. Text Mrs Miller that I come on Tuesday.",
     "confirmed",
     [("issue", None, None, None, None, "kitchen outlet broken, customer wants it replaced next week", "miller")],
     summary("the kitchen outlet is broken. the customer wants it replaced next week. mrs miller gets a text: i come on tuesday.",
             ["outlet broken", "replace next week"],
             [("problem", ["kitchen outlet broken"]), ("customer", ["replace it next week", "text her: tuesday"])],
             [("replace the kitchen outlet", "next week"), ("text mrs miller that I come on Tuesday", "today")])),
    ("14:30", "Need 10 wall plugs and 15 meters of cable for the Schmidt job.", "pending",
     [("material", "wall plugs", 10, "pcs", None, None, "schmidt"), ("material", "cable", 15, "m", None, None, "schmidt")],
     summary("10 wall plugs and 15 m of cable needed for the schmidt job.", ["10 wall plugs", "15 m cable"],
             [("material", ["10 wall plugs", "15 m cable"])], [("order 10 wall plugs and 15 m of cable", "none")])),
    ("16:40", "Remind me about the thing at the yard tomorrow.", "pending",
     [("unknown", None, None, None, None, None, None)],
     summary("a reminder about something at the yard tomorrow.", ["yard tomorrow"],
             [("reminder", ["the thing at the yard", "tomorrow"])], [("check the thing at the yard", "tomorrow")])),
]


def add():
    today = date.today().isoformat()
    rows = []
    for time, transcript, status, records, note in NOTES:
        note_id = f"demo-{today}T{time.replace(':', '-')}-00"
        summarize.save(note_id, note)
        for n, (kind, item, quantity, unit, hours, description, job) in enumerate(records, 1):
            rows.append((f"{note_id}-{n}", note_id, job, kind, item, quantity, unit, hours, description, transcript,
                         status, f"{today}T{time}:00"))
    conn = connect()
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO records (id, note_id, job, type, item, quantity, unit, hours, description,"
            " transcript, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    conn.close()
    return len(rows)


def remove():
    for path in summarize.NOTES.glob("demo-*.json"):
        path.unlink()
    conn = connect()
    with conn:
        count = conn.execute("DELETE FROM records WHERE note_id LIKE 'demo-%'").rowcount
    conn.close()
    return count


if __name__ == "__main__":
    if "--remove" in sys.argv:
        print(f"removed {remove()} demo records")
    else:
        print(f"added {add()} demo records and their summaries (remove them with --remove)")
