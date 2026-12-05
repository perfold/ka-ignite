# 3D-printed case (v4): print and assembly

Belt-worn case for the Raspberry Pi 5 (no AI HAT, no camera) with the 1.8" screen, a talk button plus an optional
second button, a spot for a buzzer or vibration motor, a 30 mm fan in the lid and a separate collar mic pod.
Outside: 74 × 126 × 29.5 mm, plus a 12 mm eyelet.

![exploded view](images/exploded-view.jpg)

More pictures: [parts](images/parts.jpg) · [what sits where, lid removed](images/layout-top-view.jpg)

## What to print

All files are in [`stl/`](stl/), in millimetres. No supports needed.

| File | Material | Lay it on the bed | Volume |
|---|---|---|---|
| `schienenplatte.stl` (rail plate) | PLA | flat side down, rail up | 4.5 cm³ |
| `mikrofon_pod.stl` (collar mic pod) | PETG | standing on its open end | 6.2 cm³ |
| `unterschale.stl` (bottom shell, for heat-set inserts) **or** `unterschale_schrauben.stl` (for self-tapping screws) | PLA | floor down | 41 cm³ |
| `deckel.stl` (lid) | PLA | outer face down, fan pocket points up | 21 cm³ |
| `guertelclip.stl` (belt clip) | PETG, it has to flex | on its side | 9 cm³ |
| `tasterhalter.stl` (button holder) | PLA | flat, switch frames up | 0.6 cm³ |
| `tastenkappen.stl` **and** `tastenkappen_4-3mm.stl` (button caps) | PLA, red + white if possible | collar down | 0.9 cm³ each |

Settings: 0.2 mm layers, 3 walls, 20 % infill, PLA 210 °C, PETG 240 °C.
Order: rail plate and mic pod first as a quick fit test, then bottom shell, lid, small parts.

Button caps: print both sets. `tastenkappen.stl` fits 6 × 6 mm switches that are 5 mm tall,
`tastenkappen_4-3mm.stl` fits 4.3 mm switches (it has a small nub). Use the set that clicks without staying pressed.

## Screws

| For | With inserts (`unterschale.stl`) | Without inserts (`unterschale_schrauben.stl`) |
|---|---|---|
| Lid → shell (4×) | M3 heat-set insert (Ø4 hole) + M3 × 8 | self-tapping 3 × 10 |
| Rail plate → shell (4×) | M3 heat-set insert + M3 × 10 countersunk | self-tapping 3 × 10 countersunk |
| Pi 5 (4×) | M2.5 heat-set insert, short (≤ 3 mm) + M2.5 × 4 | self-tapping 2.5 × 6 |
| Pico 2 WH (4×) | M2 × 6 self-tapping | M2 × 6 self-tapping |

No screws for the fan (press fit), display (frame + two dots of hot glue), buzzer (double-sided tape)
and mic (slides into the pod).

## Assembly

1. Heat-set inserts into the shell, if you use them.
2. Pi 5 on the four low posts. The GPIO pins stay free, normal jumper wires fit.
3. Pico 2 WH on its four tall posts at the top end, pins pointing down. Solder the wires to the pin tips.
   Flash it before closing the lid (USB and BOOTSEL face up).
4. Buzzer KY-006 or vibration motor on the floor under the Pico (tape), wires soldered on.
5. Switches into the button holder, legs through the holes, wires soldered to the legs.
   Slide the holder into the two slots on the inside of the side wall, put the caps in from inside.
6. Collar mic: the board slides into the pod from the open end, capsule towards the grille.
   The 3-wire cable goes through the hole in the top end to the Pico.
7. Lid: fan pressed into the pocket with the label side towards the Pi, plugged into FAN on the Pi 5.
   Display into the frame, wires to the GPIO pins, then screw the lid on.
8. Rail plate onto the front face with countersunk screws. The belt clip slides onto the rail.

## Wiring

Screen pins follow `AGENTS.md` (Joy-IT's manual). The other pins are suggestions until they are listed in `AGENTS.md`.

| Pi pin | Signal | Goes to |
|---|---|---|
| 17 / 20 | 3.3 V / GND | screen VCC / GND |
| 23 / 19 / 24 | GPIO11 SCLK / GPIO10 MOSI / GPIO8 CE0 | screen SCL / SDA / CS |
| 22 / 18 | GPIO25 / GPIO24 | screen RS (DC) / RES |
| 1 | 3.3 V | screen LED (backlight) |
| 31 + 39 | GPIO6 + GND | talk button (suggested) |
| 29 + 30 | GPIO5 + GND | second button, optional (suggested) |
| 33 + 34 | GPIO13 + GND | buzzer S and − (suggested); a vibration motor needs a transistor, not the bare pin |
| 10 / 8 / 6 / 4 | GPIO15 RXD / GPIO14 TXD / GND / 5 V | Pico GP0 TX (pin 1) / GP1 RX (pin 2) / GND (pin 3) / VSYS (pin 39) |

Mic DFR0034 → Pico: A → GP26 (pin 31), + → 3V3 OUT (pin 36, not 5 V), − → AGND (pin 33).
Twist the three wires of the collar cable. Fan → the 4-pin FAN connector on the Pi 5.
For the serial link, `dtparam=uart0=on` in `/boot/firmware/config.txt` turns on `/dev/ttyAMA0`.

## Open points against AGENTS.md

- **Pico link:** `AGENTS.md` plans USB. The case has no room for a USB plug next to the Pico, so it is built for the
  4 serial wires above. USB would need a thin cable from the Pico around to the Pi's USB ports at the other end.
- **Buttons:** `AGENTS.md` has one button. The case has two holes; the second one can stay unused.
- **LED:** `AGENTS.md` has a recording LED. The lid has no LED hole yet (easy to add).
- **Vibration motor vs buzzer:** the spot under the Pico fits either.
- **Camera:** this case has none, `AGENTS.md` still lists one.

## Not measured yet

The model uses datasheet values. Check before printing if you can: the display glass position
(the window has 0.5 mm extra on each side), the KY-006 buzzer size and the height of your switches.

Made with a Blender script (outside this repo). Display size from Joy-it (RB-TFT1.8: 50 × 34 × 5 mm),
mic board from DFRobot (DFR0034: 22 × 30 mm, some shops list 22 × 32; the pod fits both).
