"""
- the screen on the device (joy-it rb-tft1.8, st7735r, 160x128 landscape) and the white ok button
- shows what the device is doing (ready, recording, working) and each pending record, oldest first
- ok confirms the record on the screen: its status becomes confirmed. that is the only write screen/ makes
- the state comes from data/state, one word: ready, recording or working. who writes it isn't decided yet
  (proposal: device/ writes recording, pipeline/ writes working and then ready). no file means ready.
  try it: echo recording > data/state
- after a note, the ready screen shows its summary points for a minute (data/notes/<note_id>.json, written by
  outputs/summarize.py a few seconds after the records). no summary yet: the day's totals as before
- each screen animates once when it appears: text writes itself matrix-style, numbers count up, dots bounce
  while working, the saved tick draws itself. then it stands still
- also saves data/screen.png (twice the size) so the laptop view can mirror the screen
- hold ok for 2 s: writes the day's report and sends it to the laptop over bluetooth (outputs/send.py),
  the screen shows sending, then sent or why not. a short press still confirms (on release)
- mac: enter = ok, s + enter = send. pi: add --pi (spi must be on, see docs/build/README.md step 4)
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

from shared.db import connect

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
STATE = DATA / "state"
MIRROR = DATA / "screen.png"
NOTES = DATA / "notes"  # one summary per note, from outputs/summarize.py

W, H = 160, 128
OK_PIN = 5                 # gpio 5 = physical pin 29, other leg to gnd (pin 30)
ROTATION, BGR = 90, False  # calibration knobs: ROTATION = 270 if upside down, BGR = True if red and blue swap
X_OFF, Y_OFF = 0, 0        # set 1 or 2 if a stripe of noise shows at one edge
SAVED_FOR = 1.2            # seconds the "saved" tick stays up
HOLD_S = 2                 # hold ok this long to send the report
SENT_FOR = 4               # seconds "sent" or "not sent" stays up
SUMMARY_FOR = 60           # seconds the last note's summary stays on the ready screen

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


def bar(d, text):
    d.rectangle((0, H - 18, W, H), fill=BAR)
    d.text((W // 2, H - 15), text, font=font(11), fill="white", anchor="ma")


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
    bar(d, "ok = keep as note" if kind == "unknown" else "ok = save")
    return img


def ready_screen(done):
    img, d = canvas()
    d.text((4, 3), "takt", font=font(16, True), fill="#8ce99a")
    d.text((W - 4, 4), datetime.now().strftime("%H:%M"), font=font(13), fill="white", anchor="ra")
    d.text((4, 27), "today", font=font(12), fill=GREY)
    hours = sum(r["hours"] or 0 for r in done if r["type"] == "time")
    lines = [(f"{num(hours)} h logged", "time"),
             (plural(sum(r["type"] == "material" for r in done), "material"), "material"),
             (plural(sum(r["type"] == "issue" for r in done), "problem"), "issue")]
    for i, (text, kind) in enumerate(lines):
        d.text((4, 43 + i * 20), text, font=font(15, True), fill=COLOR[kind])
    bar(d, "press talk to record")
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
    bar(d, "press talk to record")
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
    bar(d, "press talk to stop")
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


def not_sent_screen(reason):
    img, d = canvas()
    d.text((W // 2, 30), "not sent", font=font(18, True), fill=COLOR["issue"], anchor="ma")
    for i, line in enumerate(wrap(d, reason, font(13))):
        d.text((W // 2, 60 + i * 17), line, font=font(13), fill="white", anchor="ma")
    bar(d, "hold ok to try again")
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


# the state word and when this screen first saw it. counted on the monotonic clock, not the file's time:
# the pi boots with an old clock and jumps hours when it syncs, which made the timer show 266:54
_seen = ["ready", 0.0]


def read_state():
    try:
        word = STATE.read_text().strip()
    except FileNotFoundError:
        word = "ready"
    word = word if word in ("recording", "working") else "ready"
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
    row = conn.execute("SELECT note_id, created_at FROM records ORDER BY note_id DESC LIMIT 1").fetchone()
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


# what to show now, and which record ok would confirm (None if ok does nothing)
def frame(conn, saved_until=0.0):
    if time.time() < saved_until:
        return saved_screen(age(("saved", saved_until))), None
    state, since = read_state()
    if state != "ready":
        age(state)  # so the screen after it plays its animation again
        return state_screen(state, time.monotonic() - since), None
    sending = send_screen()
    if sending:
        return sending, None
    waiting = pending(conn)
    if waiting:
        return record_screen(waiting[0], len(waiting), age(waiting[0]["id"])), waiting[0]["id"]
    s = last_summary(conn)
    if s and time.time() - max(s["since"], saved_until - SAVED_FOR) < SUMMARY_FOR:  # from summary or last ok
        return summary_screen(s, age(("summary", s["since"]))), None
    age("ready")
    return ready_screen(confirmed_today(conn)), None


def save_mirror(img):
    DATA.mkdir(exist_ok=True)
    tmp = MIRROR.with_suffix(".tmp.png")
    img.resize((W * 2, H * 2), Image.NEAREST).save(tmp)
    os.replace(tmp, MIRROR)  # atomic: the laptop view never reads half a file


def pi_setup(keys):
    import board
    import digitalio
    from adafruit_rgb_display import st7735
    from gpiozero import Button

    disp = st7735.ST7735R(board.SPI(), cs=digitalio.DigitalInOut(board.CE0), dc=digitalio.DigitalInOut(board.D25),
                          rst=digitalio.DigitalInOut(board.D24), baudrate=24_000_000, rotation=ROTATION, bgr=BGR,
                          x_offset=X_OFF, y_offset=Y_OFF)
    btn = Button(OK_PIN, hold_time=HOLD_S)
    held = [False]

    def on_held():
        held[0] = True
        keys.put("send")

    def on_released():  # a short press is ok, a long one was send
        if not held[0]:
            keys.put("ok")
        held[0] = False

    btn.when_held, btn.when_released = on_held, on_released
    return disp.image, btn  # keep btn referenced, else gpiozero lets the pin go


def mac_setup(keys):
    def read():
        for line in sys.stdin:
            keys.put("send" if line.strip() == "s" else "ok")

    threading.Thread(target=read, daemon=True).start()
    print(f"screen: {MIRROR.relative_to(ROOT)} · enter = ok · s + enter = send · ctrl+c to stop")
    return None, None


def run(pi):
    keys = queue.Queue()
    show, _btn = pi_setup(keys) if pi else mac_setup(keys)
    conn = connect()
    saved_until, last, mirrored, mirrored_at = 0.0, None, None, 0.0
    while True:
        img, ok_target = frame(conn, saved_until)
        try:
            if keys.get_nowait() == "send":
                send_report()
            elif ok_target and confirm(conn, ok_target):
                saved_until = time.time() + SAVED_FOR
                continue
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
            *[record_screen(r, 3 - i) for i, r in enumerate(fakes)], saved_screen(),
            working_screen(0, "sending…", "report to the laptop"), not_sent_screen("laptop not found"),
            summary_screen({"time": now[11:16], "points": ["walk 1 h", "water damage", "grey tiles", "3 bags tile adhesive"]})]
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
