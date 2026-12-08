# TAKT v5: build plan

Build order for the v5 case in [`docs/3d-print/v5/README.md`](../3d-print/v5/README.md). Each step ends with a check, so problems show up on the bench and not after the lid is screwed shut.

This is how the TAKT was built at the hackathon. It last ran on the hardware on 6 December 2026, so anything changed after that hasn't been tried on the device.

Pin numbers are physical header positions (1 to 40). GPIO numbers are what the code uses.

**Using an AI assistant:** give it this file, [`docs/3d-print/v5/README.md`](../3d-print/v5/README.md) and the main [`README.md`](../../README.md). Those three are the source of truth. Ask it to go one step at a time.

## 1. Prints

- New for v5: bottom shell and lid. Files, print settings and a ready-made print file are in [`docs/3d-print/v5/`](../3d-print/v5/README.md).
- Reused from v4: rail plate, belt clip (PETG), button holder, both sets of button caps (one white, one black). Settings are in [`docs/3d-print/README.md`](../3d-print/README.md).
- Before printing the lid, lay the screen glass-down on the table. If its plugs lift it more than 3.5 mm, the plug pocket is too shallow (the v5 README says what to change).

**Done when** the screen sits on the ledge under the lid's window and the prints match the screw holes.

## 2. Heatsink (optional)

The final build had no heatsink, only the 30 mm fan in the lid: the hackathon had no metal heatsinks. With the fan alone blowing over the bare chip, the Pi reached 85 °C within 40 seconds of running the language model and slowed itself down.

If you can get one:

- a small stick-on aluminium heatsink for the Pi 5's main chip, the big square one in the middle
- up to 10 mm tall, then it still fits under the fan

**Done when** the heatsink is on and the lid still closes, or you go without, like the hackathon build.

## 3. Set up the Pi

Follow steps 1 to 7 of "On the pi" in the main [README](../../README.md#on-the-pi): spi on, packages, audio from the earbuds, models, pairing the earbuds and the laptop. Steps 1 to 3 need the Pi's sudo password.

Leave step 8 (the services) for the end. The services hold the buttons, and the bench tests below need them free.

**Done when** the earbuds' address is in `data/earbuds` and `uv run --offline python -m pipeline.worker` gets as far as watching `data/inbox/` (ctrl+c to stop it).

## 4. Test every part on the Pi before closing

Pi on the bench, normal jumper wires. On a Pi that already runs the services, stop them first, since only one program can hold the buttons: `systemctl --user stop takt-screen takt-worker takt-summarize`.

| Part | Pi pins | Quick test |
|---|---|---|
| Screen | VCC 17, GND 20, SCL 23, SDA 19, CS 24, RS/DC 22, RES 18 | `uv run python -m screen.show --pi` shows the ready screen |
| Earbuds | bluetooth | with the screen running and the earbuds out of their case, the ready screen doesn't say "connect earbuds" |
| Talk button (white) | 31 (GPIO 6) + 39 (GND) | prints "pressed" |
| OK button (black) | 29 (GPIO 5) + 30 (GND) | prints "pressed" |
| Buzzer (Joy-IT KY-006) | 33 (GPIO 13) + 34 (GND) | plays a tone |
| Fan | FAN socket | spins once the Pi passes 50 °C |

Button and buzzer tests, using the Pi's own Python, with the screen stopped (ctrl+c):

```bash
python3 -c "from gpiozero import Button; b = Button(6); b.wait_for_press(); print('pressed')"
python3 -c "from gpiozero import Button; b = Button(5); b.wait_for_press(); print('pressed')"
python3 -c "from gpiozero import TonalBuzzer; from time import sleep; b = TonalBuzzer(13); b.play('A4'); sleep(1)"
```

**Done when** every part works on the bench. Write down any pin you changed.

## 5. Assemble

Follow steps 1 to 9 in the [v5 README](../3d-print/v5/README.md#assembly). Every jumper goes straight onto its pin, nothing bent. Take photos of the wiring before the lid goes on.

**Done when** the lid sits flat without pressing, it's screwed on, and the belt clip slides onto the rail.

## 6. Start the services and check with the lid closed

Run step 8 of the README setup: `bash system/install.sh`. Then:

- Reboot. Without anyone logging in, the screen comes up on the ready screen and doesn't say "connect earbuds".
- Record a note with the earbuds in: white button, one beep from the buzzer, say "need two boxes of 6x60 wood screws", white button, two beeps. After a few seconds the record shows up on the screen. Black saves it.
- Hold both buttons for 2 s. The report arrives on the laptop.
- Heat test: record 10 notes in a row, then run `vcgencmd measure_temp` and `vcgencmd get_throttled`. Target: under 80 °C and `throttled=0x0` (it never slowed down or ran short of power since boot). Without a heatsink, expect it to miss this.

**Done when** the note comes out right and the report reaches the laptop. If something fails, the logs are in `data/logs/`.

## 7. Keep a note of

- Any pin that differs from the wiring table in the v5 README.
- Photos of the wiring before the lid went on.
- Which heatsink you fitted, if any, and what the heat test showed.

## Decided

- The v5 case is the current one.
- Mic: bluetooth earbuds, using their hands-free mic at 16 kHz. The collar mic plan (DFRobot DFR0034 read by a Pico) was dropped because that board turned out to be a sound detector, not a mic for speech. So no Pico and no mic pod.
- Buzzer (Joy-IT KY-006), not a vibration motor. It beeps once when recording starts and twice when it stops.
- Buttons: white = talk (and discard), black = OK.
- No heatsink, only the 30 mm fan: the hackathon had no metal heatsinks.
- The screen shows when it's recording. No LED: the v5 case has a hole for one, but the final build left it out.
- No camera and no AI HAT in this version.
