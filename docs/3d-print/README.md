# 3D-printed case (v4): print and assembly

> **Old version.** The TAKT now uses the v5 case in [`v5/`](v5/README.md): no Pico and no mic pod, the mic is a pair
> of bluetooth earbuds. This page stays because v5 reuses the v4 rail plate, belt clip, button holder and button caps,
> and their print settings are here. For the current wiring, see [`v5/README.md`](v5/README.md).

Belt-worn case for the Raspberry Pi 5 (no AI HAT, no camera) with the 1.8" screen, a talk button and an OK button,
a buzzer, a 30 mm fan in the lid and a separate collar mic pod. Outside: 74 × 126 × 29.5 mm, plus a 12 mm eyelet.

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
| `tastenkappen.stl` **and** `tastenkappen_4-3mm.stl` (button caps) | PLA, white + black if possible (white = talk, black = OK) | collar down | 0.9 cm³ each |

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
4. Buzzer KY-006 on the floor under the Pico (tape), wires soldered on.
5. Switches into the button holder, legs through the holes, wires soldered to the legs.
   Slide the holder into the two slots on the inside of the side wall, put the caps in from inside.
6. Collar mic: the board slides into the pod from the open end, capsule towards the grille.
   The 3-wire cable goes through the hole in the top end to the Pico.
7. Lid: fan pressed into the pocket with the label side towards the Pi, plugged into FAN on the Pi 5.
   Screen into the frame with its pin header at the open corner of the frame, next to the screw post. Only that way
   round does the glass sit under the window. There is only 0.5 mm between the screen and the Pico underneath, so
   nothing may stick down from the pin end: solder the wires to the pins and bend the pins flat towards the case wall
   (or remove the header and solder the wires into the holes). Plug-on jumper wires don't fit there.
   Then screw the lid on.
8. Rail plate onto the front face with countersunk screws. The belt clip slides onto the rail.

## Wiring

The v4 pin list, kept for reference. The current one is in [`v5/README.md`](v5/README.md): the buttons and buzzer
keep these pins, the screen too except pin 1 (its board has no LED pin, the backlight runs from VCC), the Pico rows are gone, and the caps are now white (talk) and black (OK). Screen pins follow Joy-IT's manual.

| Pi pin | Signal | Goes to |
|---|---|---|
| 17 / 20 | 3.3 V / GND | screen VCC / GND |
| 23 / 19 / 24 | GPIO11 SCLK / GPIO10 MOSI / GPIO8 CE0 | screen SCL / SDA / CS |
| 22 / 18 | GPIO25 / GPIO24 | screen RS (DC) / RES |
| 1 | 3.3 V | screen LED (backlight) |
| 31 + 39 | GPIO6 + GND | talk button (red cap) |
| 29 + 30 | GPIO5 + GND | OK button (white cap) |
| 33 + 34 | GPIO13 + GND | buzzer KY-006: S and − |
| 10 / 8 / 6 / 4 | GPIO15 RXD / GPIO14 TXD / GND / 5 V | Pico GP0 TX (pin 1) / GP1 RX (pin 2) / GND (pin 3) / VSYS (pin 39) |

Mic DFR0034 → Pico, to start with: A → GP26 (pin 31), + → 3V3 OUT (pin 36), − → AGND (pin 33).
Step 2 of [`docs/build/README.md`](../build/README.md) checks whether it also needs two resistors and 5 V from VSYS (pin 39);
none of that changes the case.
Twist the three wires of the collar cable. Fan → the 4-pin FAN connector on the Pi 5.
For the serial link, `dtparam=uart0=on` in `/boot/firmware/config.txt` turns on `/dev/ttyAMA0`.

## Heatsink

There are 12 mm between the Pi's main chip and the fan in the lid. A stick-on heatsink up to 10 mm tall fits and leaves
2 mm for the air. The fan sits centred over the chip.

## Not measured yet

The model uses datasheet values. Check before printing if you can: the display glass position (the window is centred
on the lid and expects the glass 2.5 mm off the board's centre, away from the pin header, with 0.5 mm spare on each
side; if yours differs, the lid needs a re-export), the KY-006 buzzer size and the height of your switches.

Made with a Blender script (outside this repo). Display size from Joy-it (RB-TFT1.8: 50 × 34 × 5 mm),
mic board from DFRobot (DFR0034: 22 × 30 mm, some shops list 22 × 32; the pod fits both).
