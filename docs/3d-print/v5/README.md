# TAKT v5 case

The current case. Made from the v4 files in `docs/3d-print/stl` by `build.py` (run from the repo root:
`uv run --no-project --with trimesh --with manifold3d --with scipy --with shapely --with networkx --with rtree python docs/3d-print/v5/build.py docs/3d-print/v5`).

## What changed from v4

| | v4 | v5 |
|---|---|---|
| size | 74 x 126 x 29.5 mm | 84 x 126 x 33.5 mm |
| width | | 10 mm wider on the left: the screen's plugs point at the left wall and stay straight |
| height | | 4 mm taller: the jumper plugs on the Pi's GPIO stand straight under the lid |
| lid | screen frame closed on the pin side | old frame removed, new frame open on the pin side, plug pocket in the plate, side lip cut where the plugs pass |
| screen | glass against the plate | glass rests on a ledge 2.5 mm under the plate, window centred on the glass |
| USB-C | slot 5 mm tall | notch 16 x 9 mm, any cable plug reaches the Pi |
| top end | mic cable hole | 5.4 mm hole for the 5 mm LED |

No Pico, no mic pod, no camera. The mic is a pair of bluetooth earbuds, see the main [README](../../../README.md).

## Print

- New: `unterschale_v5.stl` (or `unterschale_schrauben_v5.stl`, same variant as your v4 print) and `deckel_v5.stl`.
- Reuse from v4: button holder, button caps, rail plate, belt clip.
- Lid: top face down on the bed, the frame and pocket then face up and need no support.
- Shell: floor down, like v4.
- Ready to print on the Prusa CORE One with the 0.4 high-flow nozzle: `TAKT-v5_COREONE_HF0.4nozzle.bgcode`
  (shell + lid flipped flat, PLA, about 2 h 12 min, 82 g). `deckel_v5_print.stl` is the lid already flipped for the bed.

Before printing, check one thing: lay the screen glass-down on the table. If the plugs lift it more than 3.5 mm, the pocket is too shallow (change `SINK` in `build.py`).

## Assembly

The left wall is the wide side with the USB-C notch. The buttons are on the right wall.

1. Pi 5 on the four low posts, USB-C port facing the notch. Self-tapping screws, this is the screw version of the shell.
   The final build had no heatsink, only the fan in the lid (the hackathon had no metal heatsinks).
   If you have one, a stick-on heatsink up to 10 mm tall fits on the Pi's main chip.
2. Buzzer (Joy-IT KY-006, passive) on the floor of the top bay (where the Pico used to be), double-sided tape.
   S to pin 33, - to pin 34, middle pin unused.
3. LED: left out of the final build. The 5.4 mm hole in the top end wall stays empty and no code uses an LED.
   (The plan was a KY-034 with pin 37 -> 100 ohm resistor -> S and - to pin 25, but it didn't light in its one test.)
4. Buttons: switches into the button holder, wires on the legs. Holder into the two slots on the right wall,
   caps in from inside (white = talk, top; black = OK, below). Talk to pins 31 + 39, OK to pins 29 + 30.
5. Plug every jumper straight onto the GPIO header, nothing bent. Run the button and buzzer wires flat
   in the gap along the right wall.
6. Lid, upside down on the table:
   - fan into its pocket, label towards the Pi, plug into FAN on the Pi
   - screen glass-down onto the ledge, glass under the window, pin header towards the left wall (open side of the frame)
   - two dots of hot glue on the board edge at the far frame wall, not on the glass
   - 7 jumpers straight onto the screen header (it has no LED pin: the backlight runs from VCC): VCC 17, GND 20, SCL 23, SDA 19, CS 24, RS/DC 22, RES 18.
     The wires drop down at the left wall and run behind the fan to the GPIO header.
7. Close: tuck the wires in, lid on, 4 screws. The lid must sit flat without pressing. If it doesn't, find the wire
   that's in the way, don't force it.
8. Rail plate onto the back with 4 countersunk screws, belt clip slides onto the rail.
9. Power through the USB-C notch. Test: screen shows the ready screen, both buttons and the buzzer work.

## Wiring (physical pin numbers)

| part | pins |
|---|---|
| screen | VCC 17, GND 20, SCL 23, SDA 19, CS 24, RS/DC 22, RES 18 |
| OK button (black) | 29 + 30 |
| talk button (white) | 31 + 39 |
| buzzer Joy-IT KY-006 | S 33, - 34 |
| fan | FAN socket on the Pi |

## Pictures

- `takt-v5-top.png`: what sits where, lid removed, cable routes
- `takt-v5-explode.png`: exploded view
- `takt-v5-lid.png`: lid from below, with and without the screen
- `takt-v5-wiring.png`: every wire, pin by pin on the GPIO header (made by `wiring.py`, from the repo root:
  `uv run --no-project --with pillow python docs/3d-print/v5/wiring.py docs/3d-print/v5/takt-v5-wiring.png`)
