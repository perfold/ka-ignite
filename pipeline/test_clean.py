"""
- checks the rules in pipeline/clean.py on hand-written notes, no model needed
- run from the repo root: uv run python -m pipeline.test_clean
"""

from pipeline import clean


def sizes(text):
    return [size for size, _start, _end in clean.find_sizes(clean.words(text))]


def material(item, quantity=1, unit="pcs"):
    return {"type": "material", "item": item, "quantity": quantity, "unit": unit}


def check_sizes():
    assert sizes("two boxes of six by sixty wood screws") == ["6x60"]
    assert sizes("4x40 screws") == ["4x40"]
    assert sizes("5 x 50 screws") == ["5x50"]
    assert sizes("3.5x30 and 3,5x40") == ["3.5x30", "3.5x40"]
    assert sizes("three point five by thirty") == ["3.5x30"]
    assert sizes("sixty-five by forty") == ["65x40"]
    assert sizes("a box of two hundred millimetre cable ties") == ["200mm"]
    assert sizes("two hundred and fifty mm") == ["250mm"]
    assert sizes("ten 22 millimetre elbows") == ["22mm"]
    assert sizes("two by four timber") == ["2x4"]
    assert sizes("22mm elbows") == ["22mm"]
    assert sizes("2.5mm cable") == ["2.5mm"]
    # numbers that aren't sizes
    assert sizes("fifteen meters of cable") == []
    assert sizes("three and a half hours") == []
    assert sizes("finished by four") == []
    assert sizes("ten wall plugs by tomorrow") == []
    assert sizes("fifteen millimetres of pipe") == []
    assert sizes("15mm of pipe") == []


def check_compact_text():
    assert clean.compact_text("I need two boxes of six by sixty wood screws, please.") == "I need two boxes of 6x60 wood screws, please."
    assert clean.compact_text("Ten 22 millimetre elbows for the Müller job.") == "Ten 22mm elbows for the Müller job."
    assert clean.compact_text("twenty metres of 2.5 millimetre cable") == "twenty metres of 2.5mm cable"
    assert clean.compact_text("Order ten wall plugs and fifteen meters of cable.") == "Order ten wall plugs and fifteen meters of cable."
    assert clean.compact_text("") == ""


def check_add_sizes():
    said = "I need two boxes of six by sixty wood screws for the miller's job."
    assert clean.add_sizes([material("wood screws")], said)[0]["item"] == "6x60 wood screws"
    assert clean.add_sizes([material("6x60 wood screws")], said)[0]["item"] == "6x60 wood screws"  # not twice
    assert clean.add_sizes([material("six by sixty wood screws")], said)[0]["item"] == "6x60 wood screws"
    two = clean.add_sizes([material("wall plugs"), material("screws")], "ten wall plugs and two boxes of four by forty screws")
    assert [r["item"] for r in two] == ["wall plugs", "4x40 screws"], two
    # a size that fits no item is left out rather than guessed
    unclear = clean.add_sizes([material("wall plugs"), material("cable")], "ten wall plugs, cable and a 6x60 for later")
    assert [r["item"] for r in unclear] == ["wall plugs", "cable"], unclear
    assert clean.compact_sizes("t-piece") == "t-piece"  # items without a size keep their hyphens
    # the model already wrote the size: it must not be added a second time
    cable = clean.add_sizes([material("2.5mm cable")], "twenty metres of 2.5 millimetre cable")
    assert cable[0]["item"] == "2.5mm cable", cable
    elbows = clean.add_sizes([material("copper elbows")], "ten 22 millimetre copper elbows")
    assert elbows[0]["item"] == "22mm copper elbows", elbows


def check_job():
    assert clean.find_job("I need two boxes of screws for the miller's job.") == "miller"
    assert clean.find_job("five metres of pipe for the miller job") == "miller"
    assert clean.find_job("Job Becker, fitted two radiators") == "becker"
    assert clean.find_job("Order ten wall plugs. Job: Schmidt.") == "schmidt"
    assert clean.find_job("order ten wall plugs job schmidt") == "schmidt"
    assert clean.find_job("the boiler at the Müller site is leaking") == "müller"
    assert clean.find_job("I need five metres of pipe for the plumbing job.") is None  # a trade, not a customer
    assert clean.find_job("Kitchen outlet is broken. Customer wants it replaced next week.") is None
    assert clean.find_job("the job took three hours") is None
    assert clean.find_job("Bathroom done. Job took three hours.") is None
    assert clean.find_job("for the job") is None
    assert clean.find_job("") is None


def check_units():
    assert clean.normal_unit("metres") == "m"
    assert clean.normal_unit("Meters") == "m"
    assert clean.normal_unit("boxes") == "box"
    assert clean.normal_unit("pieces") == "pcs"
    assert clean.normal_unit("tubes") == "tube"
    assert clean.normal_unit("") == "pcs"
    assert clean.normal_unit(None) == "pcs"
    assert clean.normal_unit("planks") == "plank"
    assert clean.normal_unit("glass") == "glass"


def check_tidy():
    said = "Order two boxes of six by sixty wood screws for the Miller job. Bathroom tiling done, three and a half hours."
    records = [
        {"type": "material", "item": "Wood screws", "quantity": 2, "unit": "boxes"},
        {"type": "time", "hours": 3.5, "description": "Bathroom tiling done."},
        {"type": "time", "hours": 3.5, "description": "Bathroom tiling done."},  # repeated by the model
    ]
    out = clean.tidy(records, said)
    assert out == [
        {"type": "material", "item": "6x60 wood screws", "quantity": 2, "unit": "box", "job": "miller"},
        {"type": "time", "hours": 3.5, "description": "bathroom tiling done", "job": "miller"},
    ], out
    assert records[0]["item"] == "Wood screws"  # the caller's records are untouched
    # impossible values are dropped, so the caller falls back to an unknown row
    bad = [
        {"type": "time", "hours": 0, "description": "replays next week"},
        {"type": "time", "hours": 30, "description": "tiling"},
        {"type": "material", "item": "screws", "quantity": 0, "unit": "box"},
        {"type": "material", "item": "", "quantity": 2, "unit": "box"},
        {"type": "issue", "description": "  "},
        {"type": "unknown"},
    ]
    assert clean.tidy(bad, "") == []


def main():
    check_sizes()
    check_compact_text()
    check_add_sizes()
    check_job()
    check_units()
    check_tidy()
    print("ok")


if __name__ == "__main__":
    main()
