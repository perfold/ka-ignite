# wiring diagram: Pi 5 GPIO header as it sits in the case (top end up, buttons right), every wire to every part
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
out = sys.argv[1]
FONTS = [("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
         ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",  # linux: same letter widths as arial
          "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf")]
F = next(pair for pair in FONTS if Path(pair[0]).exists())
f = lambda s, b=False: ImageFont.truetype(F[b], s)
W, H = 2400, 1960
im = Image.new("RGB", (W, H), (250, 248, 243)); d = ImageDraw.Draw(im)
INK, MUTE, BOARD = (30, 30, 30), (95, 95, 95), (35, 38, 42)
FUNC = {1: "3V3", 2: "5V", 3: "GPIO2", 4: "5V", 5: "GPIO3", 6: "GND", 7: "GPIO4", 8: "GPIO14", 9: "GND", 10: "GPIO15",
        11: "GPIO17", 12: "GPIO18", 13: "GPIO27", 14: "GND", 15: "GPIO22", 16: "GPIO23", 17: "3V3", 18: "GPIO24",
        19: "GPIO10", 20: "GND", 21: "GPIO9", 22: "GPIO25", 23: "GPIO11", 24: "GPIO8", 25: "GND", 26: "GPIO7",
        27: "ID_SD", 28: "ID_SC", 29: "GPIO5", 30: "GND", 31: "GPIO6", 32: "GPIO12", 33: "GPIO13", 34: "GND",
        35: "GPIO19", 36: "GPIO16", 37: "GPIO26", 38: "GPIO20", 39: "GND", 40: "GPIO21"}
XO, XE, R, PITCH, Y1 = 1150, 1250, 25, 64, 300   # odd column (inner row), even column (edge row)
HX0, HX1 = 1070, 1330
pin_xy = lambda p: (XO if p % 2 else XE, Y1 + ((p - 1) // 2) * PITCH)

# wires: (pin, colour, component side, end y, label at the part, label under it)
SCREEN = [(17, (240, 140, 30), "VCC", "3.3 V, also feeds the backlight"),
          (18, (120, 80, 40), "RES", "reset"), (19, (60, 150, 70), "SDA", "data"), (20, (40, 40, 40), "GND", "ground"),
          (22, (60, 110, 200), "RS / DC", "data/command"), (23, (140, 70, 190), "SCL", "clock"),
          (24, (150, 150, 150), "CS", "chip select")]
RIGHT = {  # part: (box y0, y1, title, sub, [(pin, colour, label)])
    "ok": (560, 720, "OK button (black)", "no resistor", [(29, (60, 110, 200), "leg A"), (30, (30, 30, 30), "leg B")]),
    "talk": (770, 930, "Talk button (white)", "no resistor", [(31, (200, 40, 40), "leg A"), (39, (130, 130, 130), "leg B")]),
    "buzz": (980, 1140, "Buzzer KY-006", "Joy-IT, middle pin empty", [(33, (240, 140, 30), "S"), (34, (130, 85, 40), "-")]),
}
used = {p for p, *_ in SCREEN} | {p for v in RIGHT.values() for p, *_ in v[4]}

def route_left(p, ys, col):
    x, y = pin_xy(p)
    ye = y if p % 2 else y + PITCH / 2
    pts = [(600, ys), (800, ys), (980, ye), (HX0, ye)] + ([(x, y)] if p % 2 else [(1200, ye), (x, y)])
    d.line(pts, fill=col, width=9, joint="curve")

def route_right(p, ys, col, resistor=False):
    x, y = pin_xy(p)
    ye = y if p % 2 == 0 else y + PITCH / 2
    pts = [(x, y)] + ([] if p % 2 == 0 else [(1200, ye)]) + [(HX1, ye), (1500, ye), (1560 if resistor else 1680, ys), (1850, ys)]
    d.line(pts, fill=col, width=9, joint="curve")
    if resistor:  # 100 ohm in the S wire
        d.rounded_rectangle((1700, ys - 17, 1800, ys + 17), radius=8, fill=(225, 200, 150), outline=INK, width=3)
        for bx, c in ((1723, (140, 80, 30)), (1740, (20, 20, 20)), (1757, (140, 80, 30)), (1780, (200, 160, 40))):
            d.rectangle((bx, ys - 16, bx + 7, ys + 16), fill=c)
        d.text((1750, ys - 24), "100 Ω", font=f(28, True), fill=INK, anchor="mb")

# title
d.text((60, 40), "TAKT v5 wiring: every wire, pin by pin", font=f(56, True), fill=INK)
d.text((60, 112), "Pi 5 GPIO header seen from above, in the case: top end (eyelet) up, buttons right. Same view as the build pictures.",
       font=f(30), fill=MUTE)

# screen (left)
d.rounded_rectangle((90, 380, 600, 1000), radius=22, fill=(70, 110, 190), outline=INK, width=4)
d.rounded_rectangle((130, 470, 440, 900), radius=10, fill=(150, 130, 200))
d.text((110, 395), '1.8" screen', font=f(40, True), fill="white")
d.text((110, 440), "labels are printed on its header", font=f(24), fill=(225, 230, 245))
for i, (p, col, lab, sub) in enumerate(SCREEN):
    ys = 500 + i * 60
    route_left(p, ys, col)
    d.text((585, ys), lab, font=f(30, True), fill="white", anchor="rm")
    d.text((612, ys - 8), f"pin {p}", font=f(24, True), fill=INK, anchor="lb")
    d.text((585, ys + 22), sub, font=f(18), fill=(225, 230, 245), anchor="rm")
# fan
d.rounded_rectangle((90, 1120, 600, 1290), radius=22, fill=(60, 60, 64), outline=INK, width=4)
d.text((115, 1140), "Fan 30 mm", font=f(40, True), fill="white")
d.text((115, 1195), "plug into the small 4-pin FAN socket", font=f(26), fill=(220, 220, 220))
d.text((115, 1230), "on the Pi, NOT on this header", font=f(26, True), fill=(255, 200, 80))

# right parts
for key, (y0, y1, title, sub, wires) in RIGHT.items():
    fill = {"ok": (20, 20, 22), "talk": (245, 245, 245), "buzz": (40, 40, 44), "led": (40, 40, 44)}[key]
    txt = INK if key == "talk" else (255, 255, 255)
    d.rounded_rectangle((1850, y0, 2330, y1), radius=22, fill=fill, outline=INK, width=4)
    d.text((1960, y0 + 20), title, font=f(36, True), fill=txt)
    d.text((1960, y0 + 64), sub, font=f(24), fill=txt)
    for i, (p, col, lab) in enumerate(wires):
        ys = y0 + 55 + i * 60 if key != "led" else y0 + 55 + i * 95
        route_right(p, ys, col, resistor=(key == "led" and lab == "S"))
        d.text((1870, ys), lab, font=f(26, True), fill=txt, anchor="lm")
        lead = key == "led" and lab == "S"  # resistor label sits above this wire, so the pin number goes below
        d.text((1838, ys + (12 if lead else -8)), f"pin {p}", font=f(24, True), fill=INK, anchor="rt" if lead else "rb")
    if key == "led":
        d.text((1960, y0 + 100), "pin 37 → 100 Ω → S", font=f(24, True), fill=(140, 230, 140))

# header on top of the wires
d.rounded_rectangle((HX0, Y1 - 60, HX1, Y1 + 19 * PITCH + 60), radius=16, fill=BOARD)
d.text(((HX0 + HX1) / 2, Y1 - 120), "TOP END ↑", font=f(30, True), fill=INK, anchor="mm")
d.text(((HX0 + HX1) / 2, Y1 + 19 * PITCH + 100), "USB / Ethernet end ↓", font=f(28, True), fill=INK, anchor="mm")
d.text((XO, Y1 - 45), "inner row", font=f(18), fill=(200, 200, 200), anchor="mm")
d.text((XE, Y1 - 45), "edge row", font=f(18), fill=(200, 200, 200), anchor="mm")
for p in range(1, 41):
    x, y = pin_xy(p)
    if p in used:
        d.ellipse((x - R, y - R, x + R, y + R), fill=(245, 200, 60), outline="white", width=3)
        d.text((x, y), str(p), font=f(24, True), fill=INK, anchor="mm")
    elif p in (2, 4):
        d.ellipse((x - R, y - R, x + R, y + R), fill=(60, 20, 20), outline=(240, 60, 60), width=5)
        d.text((x, y), str(p), font=f(22, True), fill=(255, 120, 120), anchor="mm")
    else:
        d.ellipse((x - R, y - R, x + R, y + R), fill=(70, 72, 78))
        d.text((x, y), str(p), font=f(20), fill=(150, 150, 150), anchor="mm")
d.text((HX1 + 14, Y1 + PITCH * 0.5), "5 V: never!", font=f(24, True), fill=(220, 40, 40), anchor="lm")

# rules
y = 1720
for line in ["1. Pin 1 = top end of the case, on the inner row (towards the middle of the Pi). Count from there: odd numbers inner, even numbers edge.",
             "2. Every wire is a jumper plug pushed straight onto its pin. Nothing gets bent. Pins 2 and 4 are 5 V: they would kill the screen.",
             "3. Buttons need no resistor (the Pi has one inside).",
             "4. Check each wire against this picture before you plug in power."]:
    d.text((60, y), line, font=f(29), fill=INK); y += 52
im.save(out)
print("ok", out)
