"""
- the screen on the device (joy-it rb-tft1.8, st7735r, 160x128 landscape) and the ok and talk buttons
- shows what the device is doing (ready, recording, working) and each pending record, oldest first
- ok confirms the record on the screen (confirmed), talk discards it (rejected, the row is kept).
  those are the only writes screen/ makes to the database
- talk with no record on the screen records a note from the earbuds (pipeline/record.py): once the mic is really on
  (about a second, the screen says connecting until then), one beep and the recording screen. talk again stops it: two beeps, then working while pipeline/worker.py handles it.
  a slip under half a second is dropped, and a recording stops by itself after 2 minutes
- the state comes from data/state, one word: ready, recording, working or missed (no speech heard or the note
  failed: "didn't catch that" for a few seconds, then as ready). who writes it isn't decided yet
  (proposal: device/ writes recording, pipeline/ writes working and then ready). no file means ready.
  try it: echo recording > data/state
- after a note, the ready screen shows its summary points for a minute (data/notes/<note_id>.json, written by
  outputs/summarize.py a few seconds after the records). no summary yet: the day's totals as before
- each screen animates once when it appears: text writes itself matrix-style, numbers count up, dots bounce
  while working, the saved tick draws itself. then it stands still
- data/earbuds holds the earbuds' bluetooth address. while they aren't connected, the bar on the ready screen says
  connect earbuds (checked every few seconds with bluetoothctl). no file: no check, the bar is as before
- also saves data/screen.png (twice the size) so the laptop view can mirror the screen
- hold both buttons for 2 s: writes the day's report and sends it to the laptop over bluetooth (outputs/send.py),
  the screen shows sending, then sent or why not. a short press on either still does its own job (on release)
- mac: enter = ok, d + enter = talk (discard), s + enter = send. pi: add --pi (spi must be on, see docs/build/README.md step 4)
- run from the repo root: uv run python -m screen.show [--pi | --shots]
"""

import json
import math
import os
import queue
import random
import subprocess
import sys
import threading
import time
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from pipeline import record
from shared.db import connect

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
STATE = DATA / "state"
MIRROR = DATA / "screen.png"
NOTES = DATA / "notes"  # one summary per note, from outputs/summarize.py
EARBUDS = DATA / "earbuds"  # the earbuds' address, e.g. 24:B2:31:F3:32:1E, like data/laptop for outputs/send.py

W, H = 160, 128
OK_PIN = 5                 # gpio 5 = physical pin 29, other leg to gnd (pin 30)
TALK_PIN = 6               # gpio 6 = physical pin 31, other leg to gnd (pin 39). only one program can hold it
OK_NAME, TALK_NAME = "black", "white"  # the buttons by their cap colour, the only names the worker sees
BUZZER_PIN = 13            # gpio 13 = physical pin 33, - to gnd (pin 34). passive, so it needs a tone
ROTATION, BGR = 90, False  # calibration knobs: ROTATION = 270 if upside down, BGR = True if red and blue swap
X_OFF, Y_OFF = 0, 0        # set 1 or 2 if a stripe of noise shows at one edge
SAVED_FOR = 1.2            # seconds the "saved" tick stays up
HOLD_S = 2                 # hold both buttons this long to send the report
SENT_FOR = 4               # seconds "sent" or "not sent" stays up
SUMMARY_FOR = 60           # seconds the last note's summary stays on the ready screen
MISSED_FOR = 4             # seconds "didn't catch that" stays up
EARBUDS_EVERY = 5          # seconds between earbud checks
MIN_RECORD_S = 0.8         # talk presses this soon after recording starts are the start press bouncing
MAX_RECORD_S = 120         # a forgotten recording stops by itself

FONTS = {  # first file that exists wins: macos while developing, raspberry pi os on the device
    False: ["/System/Library/Fonts/Supplemental/Arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"],
    True: ["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
}
COLOR = {"material": "#2f9e44", "time": "#e8a317", "issue": "#e03131", "unknown": "#868e96"}
LABEL = {"material": "material", "time": "time", "issue": "problem", "unknown": "not sure"}
GREY, BAR, MATRIX = "#9a9a9a", "#262626", "#8ce99a"
GLYPHS = "abcdefghjkmnpqrstuvwxyz0123456789#$%&*+=<>?"
CHAR_S, FLICKER_S, COUNT_S = 0.02, 0.12, 0.6  # seconds per letter, flicker before a letter locks, count-up
PILLS = [(0.9, 0.37, 0.0), (1.3, 0.53, 2.1), (1.1, 0.29, 4.2), (0.7, 0.61, 1.0)]  # per pill: hz, slow hz, phase


@lru_cache
def font(size, bold=False):
    for path in FONTS[bold]:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)  # works, just plainer. on the pi: sudo apt install fonts-dejavu-core


# 3.5 -> "3.5", 15.0 -> "15", None -> ""
def num(value):
    return f"{value:g}" if isinstance(value, (int, float)) else ""


def plural(n, word):
    return f"{num(n)} {word}{'' if n == 1 else 's'}"


def canvas():
    img = Image.new("RGB", (W, H), "black")
    return img, ImageDraw.Draw(img)


def bar(d, text, fill=BAR):
    d.rectangle((0, H - 18, W, H), fill=fill)
    d.text((W // 2, H - 15), text, font=font(11), fill="white", anchor="ma")


# whether the earbuds are connected: True, False, or None when unknown (no data/earbuds, or no bluetoothctl here)
_earbuds = [None]


def earbuds_connected():
    try:
        address = EARBUDS.read_text().strip()
    except FileNotFoundError:
        return None
    if not address:
        return None
    try:
        out = subprocess.run(["bluetoothctl", "info", address], capture_output=True, text=True, timeout=5).stdout
    except (FileNotFoundError, subprocess.TimeoutExpired):  # no bluetooth tools on this computer, or it hung
        return None
    return "Connected: yes" in out


# checks in the background, so a slow bluetoothctl never stalls the animations
def watch_earbuds():
    def work():
        while True:
            _earbuds[0] = earbuds_connected()
            time.sleep(EARBUDS_EVERY)

    threading.Thread(target=work, daemon=True).start()


# the ready screens' bar: what talk does, or a red warning when talk would record nothing
def talk_bar(d):
    if _earbuds[0] is False:
        bar(d, "connect earbuds", COLOR["issue"])
    else:
        bar(d, f"press {TALK_NAME} to record")


# text that writes itself, matrix-style: letters flicker green, then lock in, left to right.
# t = seconds since this line started (before 0: nothing yet), None = done. returns how long the line takes
def decode(d, xy, text, f, fill, t=None):
    if t is None:
        d.text(xy, text, font=f, fill=fill)
        return len(text) * CHAR_S
    n = max(0, min(len(text), int(t / CHAR_S)))                 # locked letters
    m = max(n, min(len(text), int((t + FLICKER_S) / CHAR_S)))   # letters still flickering
    rnd = random.Random(f"{text}{int(t * 30)}")  # new noise 30 times a second, its own per line
    d.text(xy, text[:n], font=f, fill=fill)
    noise = "".join(c if c == " " else rnd.choice(GLYPHS) for c in text[n:m])
    d.text((xy[0] + d.textlength(text[:n], font=f), xy[1]), noise, font=f, fill=MATRIX)
    return len(text) * CHAR_S


# a number counting up from 0, fast first and slow at the end. whole numbers stay whole
def count(value, t=None):
    if t is None or not isinstance(value, (int, float)):
        return value
    v = value * (1 - (1 - min(1, t / COUNT_S)) ** 3)
    return round(v) if float(value).is_integer() else round(v, 1)


# break text into lines that fit the screen, "…" if it needs more than `lines`
def wrap(d, text, f, lines=2, width=W - 8):
    out = [""]
    for word in (text or "").split():
        t = f"{out[-1]} {word}".strip()
        if d.textlength(t, font=f) <= width or not out[-1]:
            out[-1] = t
        else:
            out.append(word)
    if len(out) > lines:
        out = out[:lines]
        out[-1] += "…"
    return out


def record_screen(r, left, t=None):
    img, d = canvas()
    kind = r["type"] if r["type"] in COLOR else "unknown"
    c = COLOR[kind]
    d.rectangle((0, 0, W, 18), fill=c)
    d.text((4, 2), LABEL[kind], font=font(13, True), fill="white")
    corner = f"{left} left" if left > 1 else r["created_at"][11:16]
    d.text((W - 4, 2), corner, font=font(13), fill="white", anchor="ra")
    if kind == "material":
        main, value, unit = r["item"], r["quantity"], r["unit"] or ""
    elif kind == "time":
        main, value, unit = r["description"], r["hours"], "h"
    else:
        main, value, unit = r["description"] if kind == "issue" else r["transcript"], None, None
    start = 0.0
    for i, line in enumerate(wrap(d, main, font(15, True), lines=3 if unit is None else 2)):
        start += decode(d, (4, 23 + i * 18), line, font(15, True), "white", None if t is None else t - start)
    if unit is not None:
        d.text((4, 62), f"{num(count(value, t))} {unit}", font=font(24, True), fill=c)
    d.text((4, 93), r["job"] or "", font=font(12), fill=GREY)
    bar(d, f"{OK_NAME} {'keep' if kind == 'unknown' else 'save'} · {TALK_NAME} discard")
    return img


def ready_screen(done):
    img, d = canvas()
    now = datetime.now()
    date_text = f"{now.day} {now.strftime('%b').lower()}"  # "6 dec": the full month doesn't fit next to the clock
    d.text((4, 3), date_text, font=font(16, True), fill="#8ce99a")
    d.text((W - 4, 4), now.strftime("%H:%M"), font=font(13), fill="white", anchor="ra")
    d.text((4, 27), "today", font=font(12), fill=GREY)
    hours = sum(r["hours"] or 0 for r in done if r["type"] == "time")
    lines = [(f"{num(hours)} h logged", "time"),
             (plural(sum(r["type"] == "material" for r in done), "material"), "material"),
             (plural(sum(r["type"] == "issue" for r in done), "problem"), "issue")]
    for i, (text, kind) in enumerate(lines):
        d.text((4, 43 + i * 20), text, font=font(15, True), fill=COLOR[kind])
    talk_bar(d)
    return img


def summary_screen(s, t=None):
    img, d = canvas()
    d.text((4, 3), "last note", font=font(13, True), fill="#8ce99a")
    d.text((W - 4, 4), s["time"], font=font(13), fill=GREY, anchor="ra")
    start = 0.0
    for i, point in enumerate(s["points"][:4]):  # one line after another
        y = 26 + i * 20
        if t is None or t >= start:
            d.rectangle((4, y + 6, 8, y + 10), fill=MATRIX)
        line = wrap(d, point, font(14, True), lines=1, width=W - 17)[0]
        start += decode(d, (13, y), line, font(14, True), "white", None if t is None else t - start)
    talk_bar(d)
    return img


@lru_cache
def glow():  # yellow at the top to orange at the bottom: taller pills reach into the yellow
    g = Image.new("RGB", (W, H))
    for y in range(H):
        f = min(1, max(0, (y - 14) / 70))
        g.paste((round(252 - 12 * f), round(226 - 76 * f), round(80 - 40 * f)), (0, y, W, y + 1))
    return g


# 4 capsules that stretch and shrink on their own, like a voice visualiser. not the real mic level:
# the audio is in pipeline/, so this only shows that it is listening. seconds drives it, so frames repeat
def recording_screen(seconds):
    img, d = canvas()
    k = 4  # drawn 4x bigger and scaled down, so the round ends are smooth
    mask = Image.new("L", (W * k, H * k))
    m = ImageDraw.Draw(mask)
    w, gap, cy = 24, 4, 47
    x = (W - 4 * w - 3 * gap) / 2
    for hz, slow, phase in PILLS:
        fast = 0.5 + 0.5 * math.sin(2 * math.pi * hz * seconds + phase)
        drift = 0.5 + 0.5 * math.sin(2 * math.pi * slow * seconds + phase * 1.7)
        h = w + 42 * fast * (0.35 + 0.65 * drift)
        m.rounded_rectangle((x * k, (cy - h / 2) * k, (x + w) * k, (cy + h / 2) * k), radius=w * k // 2, fill=255)
        x += w + gap
    img.paste(glow(), mask=mask.resize((W, H), Image.BOX))
    t = f"{int(seconds) // 60:02d}:{int(seconds) % 60:02d}"
    f = font(14, True)
    pw = d.textlength(t, font=f) + 28
    d.rounded_rectangle((W / 2 - pw / 2, 84, W / 2 + pw / 2, 104), radius=10, fill=BAR)
    d.ellipse((W / 2 - pw / 2 + 9, 91, W / 2 - pw / 2 + 15, 97), fill=COLOR["issue"])
    d.text((W / 2 + 7, 94), t, font=f, fill="white", anchor="mm")
    bar(d, f"press {TALK_NAME} to stop")
    return img


# the 4 recording pills shrink into dots, then the dots hop one after another
def working_screen(seconds, text="working…", hint="one moment"):
    img, d = canvas()
    k = 4
    mask = Image.new("L", (W * k, H * k))
    m = ImageDraw.Draw(mask)
    shrink = max(0, 1 - seconds / 0.35)
    for i in range(4):
        cx = W / 2 + (i - 1.5) * 28
        w, h = 14 + 10 * shrink, 14 + 30 * shrink
        cy = 47 - 10 * (1 - shrink) * max(0, math.sin(2 * math.pi * 1.1 * seconds - i * 0.8)) ** 2
        m.rounded_rectangle(((cx - w / 2) * k, (cy - h / 2) * k, (cx + w / 2) * k, (cy + h / 2) * k),
                            radius=w * k // 2, fill=255)
    img.paste(glow(), mask=mask.resize((W, H), Image.BOX))
    d.text((W // 2, 76), text, font=font(18, True), fill="white", anchor="ma")
    bar(d, hint)
    return img


def state_screen(state, seconds):
    return recording_screen(seconds) if state == "recording" else working_screen(seconds)


# the tick draws itself in 0.35 s. t = seconds since saved, None = done
def saved_screen(t=None, text="saved"):
    img, d = canvas()
    pts = [(58, 50), (72, 64), (102, 32)]
    left = sum(math.dist(a, b) for a, b in zip(pts, pts[1:])) * (1 if t is None else 1 - (1 - min(1, t / 0.35)) ** 2)
    path = pts[:1]
    for a, b in zip(pts, pts[1:]):
        f = max(0, min(1, left / math.dist(a, b)))
        path.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
        left -= math.dist(a, b)
    if t is None or t > 0:
        d.line(path, fill=COLOR["material"], width=7, joint="curve")
    d.text((W // 2, 80), text, font=font(18, True), fill="white", anchor="ma")
    return img


# the cross draws itself in 0.35 s, one stroke after the other, where the saved tick would be
def discarded_screen(t=None):
    img, d = canvas()
    done = 1 if t is None else 1 - (1 - min(1, t / 0.35)) ** 2
    for i, (a, b) in enumerate((((64, 30), (96, 62)), ((96, 30), (64, 62)))):
        f = max(0, min(1, done * 2 - i))  # first stroke in the first half, second in the second
        if f > 0:
            d.line((a, (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)), fill=COLOR["issue"], width=7)
    d.text((W // 2, 80), "discarded", font=font(18, True), fill="white", anchor="ma")
    return img


# the worker heard no speech or the note failed. t = seconds since it showed, None = done
def missed_screen(t=None):
    img, d = canvas()
    d.text((W // 2, 8), "?", font=font(40, True), fill=COLOR["unknown"], anchor="ma")
    text, f = "didn't catch that", font(16, True)  # 18 is too wide for the screen
    decode(d, ((W - d.textlength(text, font=f)) / 2, 60), text, f, "white", t)
    d.text((W // 2, 84), "nothing saved", font=font(13), fill=GREY, anchor="ma")
    bar(d, f"press {TALK_NAME} to try again")
    return img


def not_sent_screen(reason):
    img, d = canvas()
    d.text((W // 2, 30), "not sent", font=font(18, True), fill=COLOR["issue"], anchor="ma")
    for i, line in enumerate(wrap(d, reason, font(13))):
        d.text((W // 2, 60 + i * 17), line, font=font(13), fill="white", anchor="ma")
    bar(d, "hold both to try again")
    return img


# the report on its way to the laptop: [word, since (monotonic), short reason]. word: None, sending, sent, failed
_send = [None, 0.0, ""]


def send_report():
    if _send[0] == "sending":
        return
    _send[:] = ["sending", time.monotonic(), ""]

    def work():  # its own process: writing the pdf would stall the animations in this one
        try:
            out = subprocess.run([sys.executable, "-m", "outputs.send"], cwd=ROOT, capture_output=True, text=True,
                                 timeout=300)
        except subprocess.TimeoutExpired:
            _send[:] = ["failed", time.monotonic(), "no answer"]
            return
        print(f"send: {(out.stdout or out.stderr).strip()}")
        reason = (out.stderr.strip().splitlines() or ["unknown error"])[-1].split(":")[0]
        _send[:] = ["sent", time.monotonic(), ""] if out.returncode == 0 else ["failed", time.monotonic(), reason]

    threading.Thread(target=work, daemon=True).start()


def send_screen():
    word, since, reason = _send
    t = time.monotonic() - since
    if word == "sending":
        return working_screen(t, "sending…", "report to the laptop")
    if word and t < SENT_FOR:
        return saved_screen(t, "sent") if word == "sent" else not_sent_screen(reason)
    return None


# the recording talk controls: [phase, pw-record process, file, since (monotonic)]. phase: None, connecting, recording
_rec = [None, None, None, 0.0]
_stopped = [0.0]  # when the last recording stopped (monotonic): a bounce of that press mustn't start the next one
_beep = [lambda times, long=False: None]  # pi_setup puts the buzzer here: beep(1) start, beep(2) stop, long = error


# talk with no record on the screen: start a recording, or stop the one that's running
def toggle_recording():
    phase, _proc, _path, since = _rec
    if phase == "recording":
        if time.monotonic() - since >= MIN_RECORD_S:
            stop_recording()
    elif phase is None and _send[0] != "sending" and time.monotonic() - _stopped[0] >= MIN_RECORD_S:
        _rec[:] = ["connecting", None, None, time.monotonic()]
        threading.Thread(target=begin_recording, daemon=True).start()


# connects the earbuds if they dropped (a few seconds at most), then records. its own thread, so the screen moves
def begin_recording():
    address = record.earbuds_address()
    try:
        if address and not record.connect(address):
            raise RuntimeError(f"earbuds at {address} didn't connect")
        proc, path = record.start(address)
    except (OSError, RuntimeError) as error:  # earbuds in the case, or no pw-record on this computer
        print(f"record: {error}")
        _rec[:] = [None, None, None, 0.0]
        if address:
            _earbuds[0] = False  # the red bar now, not at the next check
        _beep[0](1, long=True)
        return
    if not record.live(path):  # the beep waits for the mic to really be on, or a first word said at the beep is lost
        print("record: the mic sent no sound in time, recording anyway")
    record.write_state("recording")  # the screen shows the recording screen from this word
    _rec[:] = ["recording", proc, path, time.monotonic()]
    _beep[0](1)


def stop_recording():
    _phase, proc, path, _since = _rec
    _rec[:] = [None, None, None, 0.0]
    _stopped[0] = time.monotonic()
    done = record.stop(proc, path)
    _beep[0](2)
    record.write_state("working" if done else "missed")  # pipeline/worker.py takes it from here


# the state word and when this screen first saw it. counted on the monotonic clock, not the file's time:
# the pi boots with an old clock and jumps hours when it syncs, which made the timer show 266:54
_seen = ["ready", 0.0]


def read_state():
    try:
        word = STATE.read_text().strip()
    except FileNotFoundError:
        word = "ready"
    word = word if word in ("recording", "working", "missed") else "ready"
    if word != _seen[0]:
        _seen[:] = [word, time.monotonic()]
    return word, _seen[1]


# seconds since this screen first showed, so each screen animates once when it appears
_shown = [None, 0.0]


def age(key):
    if key != _shown[0]:
        _shown[:] = [key, time.monotonic()]
    return time.monotonic() - _shown[1]


def pending(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM records WHERE status = 'pending' ORDER BY created_at, id")]


def confirmed_today(conn):
    return [dict(r) for r in conn.execute(
        "SELECT * FROM records WHERE status = 'confirmed' AND created_at LIKE ?", (date.today().isoformat() + "%",))]


# the newest note's screen points and since when they exist, or None while it has no summary
def last_summary(conn):
    row = conn.execute("SELECT note_id, created_at FROM records WHERE status != 'rejected' "  # a discarded note isn't shown
                       "ORDER BY note_id DESC LIMIT 1").fetchone()
    if not row:
        return None
    path = NOTES / f'{row["note_id"]}.json'
    try:
        points = [p for p in json.loads(path.read_text(encoding="utf-8"))["screen"] if isinstance(p, str) and p.strip()]
        since = path.stat().st_mtime
    except (OSError, ValueError, KeyError, TypeError):  # none yet, or half written by hand
        return None
    return {"time": row["created_at"][11:16], "points": points, "since": since} if points else None


# the only write: pending -> confirmed. false if someone else confirmed it first
def confirm(conn, record_id):
    with conn:
        return conn.execute("UPDATE records SET status = 'confirmed' WHERE id = ? AND status = 'pending'",
                            (record_id,)).rowcount == 1


# the other write: pending -> rejected. the row stays, so nothing is lost. false if it was handled already
def reject(conn, record_id):
    with conn:
        return conn.execute("UPDATE records SET status = 'rejected' WHERE id = ? AND status = 'pending'",
                            (record_id,)).rowcount == 1


# what to show now, and which record ok would confirm or talk discard (None if they do nothing)
def frame(conn, saved_until=0.0, discarded=False):
    if time.time() < saved_until:
        t = age(("saved", saved_until))
        return (discarded_screen(t) if discarded else saved_screen(t)), None
    if _rec[0] == "connecting":
        return working_screen(time.monotonic() - _rec[3], "connecting…", "earbuds"), None
    state, since = read_state()
    if state in ("recording", "working"):
        age(state)  # so the screen after it plays its animation again
        return state_screen(state, time.monotonic() - since), None
    if state == "missed" and time.monotonic() - since < MISSED_FOR:  # after that the word stays, the screen moves on
        return missed_screen(age(("missed", since))), None
    sending = send_screen()
    if sending:
        return sending, None
    waiting = pending(conn)
    if waiting:
        return record_screen(waiting[0], len(waiting), age(waiting[0]["id"])), waiting[0]["id"]
    s = last_summary(conn)
    last_ok = 0.0 if discarded else saved_until - SAVED_FOR  # a discard doesn't bring an older summary back
    if s and time.time() - max(s["since"], last_ok) < SUMMARY_FOR:  # from summary or last ok
        return summary_screen(s, age(("summary", s["since"]))), None
    age("ready")
    return ready_screen(confirmed_today(conn)), None


def save_mirror(img):
    DATA.mkdir(exist_ok=True)
    tmp = MIRROR.with_suffix(".tmp.png")
    img.resize((W * 2, H * 2), Image.NEAREST).save(tmp)
    os.replace(tmp, MIRROR)  # atomic: the laptop view never reads half a file


# a short press on either button does its own job when let go. both held for HOLD_S sends the report.
# a press that was part of both does nothing on its own, so a sync that's let go too soon can't save or discard
def setup_buttons(keys):
    from gpiozero import Button

    ok_btn = Button(OK_PIN, hold_time=HOLD_S, bounce_time=0.03)
    talk_btn = Button(TALK_PIN, hold_time=HOLD_S, bounce_time=0.03)
    chord = [False, False]  # [both were down together, report sent already]

    def pressed():
        if ok_btn.is_pressed and talk_btn.is_pressed:
            chord[0] = True

    def held():  # each button's own hold timer: whichever runs out while both are down sends
        if chord[0] and not chord[1] and ok_btn.is_pressed and talk_btn.is_pressed:
            chord[1] = True
            keys.put("send")

    def released(key):
        def handler():
            if not chord[0]:
                keys.put(key)
            elif not (ok_btn.is_pressed or talk_btn.is_pressed):
                chord[:] = [False, False]  # both up again: the next press starts fresh
        return handler

    for b, key in ((ok_btn, "ok"), (talk_btn, "talk")):
        b.when_pressed, b.when_held, b.when_released = pressed, held, released(key)
    return ok_btn, talk_btn


def pi_setup(keys):
    import board
    import digitalio
    from adafruit_rgb_display import st7735
    from gpiozero import TonalBuzzer
    from gpiozero.tones import Tone

    disp = st7735.ST7735R(board.SPI(), cs=digitalio.DigitalInOut(board.CE0), dc=digitalio.DigitalInOut(board.D25),
                          rst=digitalio.DigitalInOut(board.D24), baudrate=24_000_000, rotation=ROTATION, bgr=BGR,
                          x_offset=X_OFF, y_offset=Y_OFF)
    btn, talk = setup_buttons(keys)
    buzzer = TonalBuzzer(BUZZER_PIN)

    def beep(times, long=False):
        def work():  # its own thread, so the screen keeps moving while it beeps
            for _ in range(times):
                buzzer.play(Tone("A4" if long else "A5"))  # an error is lower and longer
                time.sleep(0.5 if long else 0.12)
                buzzer.stop()
                time.sleep(0.1)

        threading.Thread(target=work, daemon=True).start()

    _beep[0] = beep
    return disp.image, (btn, talk, buzzer)  # keep them referenced, else gpiozero lets the pins go


def mac_setup(keys):
    def read():
        for line in sys.stdin:
            keys.put({"s": "send", "d": "talk"}.get(line.strip(), "ok"))

    threading.Thread(target=read, daemon=True).start()
    _beep[0] = lambda times, long=False: print("beep " * times + ("(long)" if long else ""))  # no buzzer here
    print(f"screen: {MIRROR.relative_to(ROOT)} · enter = ok · d + enter = talk (discard or record) · s + enter = send · ctrl+c to stop")
    return None, None


def run(pi):
    keys = queue.Queue()
    show, _btn = pi_setup(keys) if pi else mac_setup(keys)
    watch_earbuds()
    conn = connect()
    if read_state()[0] == "recording":
        record.write_state("ready")  # left over from a screen that stopped mid-recording
    saved_until, discarded, last, mirrored, mirrored_at = 0.0, False, None, None, 0.0
    while True:
        if _rec[0] == "recording" and (time.monotonic() - _rec[3] > MAX_RECORD_S or _rec[1].poll() is not None):
            stop_recording()  # forgotten, or pw-record ended by itself because the earbuds went away
        img, ok_target = frame(conn, saved_until, discarded)
        try:
            key = keys.get_nowait()
            if key == "send" and _rec[0] is None:  # one bluetooth job at a time: not while the earbuds record
                send_report()
            elif key == "ok" and ok_target and confirm(conn, ok_target):
                saved_until, discarded = time.time() + SAVED_FOR, False
                continue
            elif key == "talk" and ok_target and reject(conn, ok_target):
                saved_until, discarded = time.time() + SAVED_FOR, True
                continue
            elif key == "talk" and not ok_target and time.time() >= saved_until:  # on the tick or cross: a bounce
                toggle_recording()
        except queue.Empty:
            pass
        if img.tobytes() != last:
            last = img.tobytes()
            if show:
                show(img)
        if last != mirrored and time.time() - mirrored_at >= 1:  # the laptop needs a picture a second, not 15
            save_mirror(img)
            mirrored, mirrored_at = last, time.time()
        time.sleep(0.06)  # about 15 frames a second while the recording pills move


# every screen once in data/screen-shots.png, to check the layout without a database
def shots():
    now = datetime.now().isoformat(timespec="seconds")
    base = dict(note_id="demo", job="bathroom müller", transcript="", created_at=now, item=None, quantity=None,
                unit=None, hours=None, description=None)
    fakes = [dict(base, type="material", item="wood screws 6x60", quantity=2, unit="box"),
             dict(base, type="time", description="tiling the bathroom", hours=3.5),
             dict(base, type="issue", description="drain under the sink leaks, needs a plumber"),
             dict(base, type="unknown", job=None, transcript="uh the thing at the back, we'll see tomorrow")]
    imgs = [ready_screen(fakes[:3]), state_screen("recording", 7), state_screen("working", 0),
            *[record_screen(r, 3 - i) for i, r in enumerate(fakes)], saved_screen(), discarded_screen(), missed_screen(),
            working_screen(0, "sending…", "report to the laptop"), not_sent_screen("laptop not found"),
            summary_screen({"time": now[11:16], "points": ["walk 1 h", "water damage", "grey tiles", "3 bags tile adhesive"]})]
    _earbuds[0] = False
    imgs.append(ready_screen(fakes[:3]))  # as it looks while the earbuds aren't connected
    _earbuds[0] = None
    cols, s, gap = 4, 2, 12
    sheet = Image.new("RGB", (gap + cols * (W * s + gap), gap + -(-len(imgs) // cols) * (H * s + gap)), "#5c5c5c")
    for i, im in enumerate(imgs):
        sheet.paste(im.resize((W * s, H * s), Image.NEAREST), (gap + i % cols * (W * s + gap), gap + i // cols * (H * s + gap)))
    DATA.mkdir(exist_ok=True)
    sheet.save(DATA / "screen-shots.png")
    print(DATA / "screen-shots.png")


if __name__ == "__main__":
    try:
        shots() if "--shots" in sys.argv else run("--pi" in sys.argv)
    except KeyboardInterrupt:
        pass
