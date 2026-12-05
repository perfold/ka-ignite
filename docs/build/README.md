# TAKT v4: build plan

Build order for Minh's case design in [`docs/3d-print/README.md`](../3d-print/README.md). Each step ends with a check, so problems show up on the bench and not after the lid is screwed shut.

Pin numbers are physical header positions (1 to 40). GPIO numbers are what the code uses.

**Using an AI assistant:** give it this file, [`docs/3d-print/README.md`](../3d-print/README.md) and the Hardware section of [`AGENTS.md`](../../AGENTS.md). Those three are the source of truth. Ask it to go one step at a time.

## 1. Prints

Started (thanks Jon). Order: rail plate and mic pod first as a fit test, then bottom shell (inserts or screw version), lid, belt clip (PETG), button holder, both sets of button caps. Settings are in Minh's README.

**Done when** the mic board slides into the pod and the prints match the screw holes.

## 2. Bench-test the mic first

This is the riskiest part, so test it on a breadboard before anything is soldered into the case.

- Wire the DFR0034 to the Pico as in Minh's README: A to GP26 (pin 31), + to 3V3 OUT (pin 36), − to AGND (pin 33).
- Pico code: sample GP26 at a steady rate using DMA, not a Python loop. Filter and downsample to 16 kHz on the Pico, then send 16-bit samples.
- Why downsample on the Pico: the serial link at 921600 baud carries about 92 KB/s. 16 kHz audio needs 32 KB/s, raw 48 kHz would need 96 KB/s and doesn't fit.
- For the bench test, sending over USB is fine. In the case it goes over the 4 serial wires.
- Record 10 seconds of speech with the mic at collar distance, save it as a 16 kHz mono WAV and send it to Sherwin, who runs speech-to-text on it.
- If it sounds clipped or crackly: the sensor's amplifier probably needs 5 V instead of 3.3 V, plus two resistors to re-centre the signal. The details are in `AGENTS.md` under Hardware.

**Done when** speech-to-text gets a spoken test sentence right.

## 3. Add a heatsink

The fan on its own isn't enough. With the fan blowing over the bare chip, the Pi reached 85 °C within 40 seconds of running the language model and slowed itself down (11.5 s per note became 16 s).

- Get a small stick-on aluminium heatsink for the Pi 5's main chip, the big square one in the middle.
- Check it fits under the 30 mm fan in the lid. The case is 29.5 mm tall on the outside.

**Done when** the heatsink is on and the lid still closes. Sherwin reruns the heat test after step 6.

## 4. Test every part on the Pi before closing

Pi on the bench, normal jumper wires. Ask Sherwin first to turn on SPI (screen) and UART (Pico link), because both need the Pi's sudo password.

| Part | Pi pins | Quick test |
|---|---|---|
| Screen | as in Minh's README | Joy-IT's example shows something |
| Talk button | 31 (GPIO 6) + 39 (GND) | prints "pressed" |
| OK button | 29 (GPIO 5) + 30 (GND) | prints "pressed" |
| Buzzer KY-006 | 33 (GPIO 13) + 34 (GND) | plays a tone |
| Pico serial link | 8, 10, 6, 4 to Pico GP1, GP0, GND, VSYS | samples arrive on `/dev/ttyAMA0` |
| Fan | FAN socket | spins once the Pi passes 50 °C |

Button and buzzer tests, using the Pi's own Python:

```bash
python3 -c "from gpiozero import Button; b = Button(6); b.wait_for_press(); print('pressed')"
python3 -c "from gpiozero import TonalBuzzer; from time import sleep; b = TonalBuzzer(13); b.play('A4'); sleep(1)"
```

**Done when** every part works on the bench. Write down any pin you changed.

## 5. Assemble

Follow steps 1 to 8 in Minh's README. Flash the Pico before the lid goes on (its USB and BOOTSEL face up).

**Done when** the lid is screwed on and the belt clip slides onto the rail.

## 6. Final check with the lid closed

- It boots, the screen lights up, both buttons and the buzzer work.
- Record one more mic clip through the closed case and send it to Sherwin.
- Tell Sherwin, who runs the 10-note heat test. Target: under 80 °C, no slowdown.

**Done when** the clip transcribes correctly and the heat test passes.

## 7. Send back

- The final pin for every part, so they go into `AGENTS.md` and the software uses the same ones.
- Photos of the wiring before the lid goes on.
- Which heatsink you fitted.

## Still open

Don't wait on these for steps 1 to 4.

- **Buzzer or vibration motor:** the plan was one buzz on start and two on stop. The spot under the Pico fits either. A motor needs a transistor and a diode, not the bare pin.
- **Recording LED:** the lid has no hole for it. Add one, or drop the LED since the screen already shows when it's recording.
- **Mic power:** 3.3 V in Minh's wiring, 5 V plus resistors in `AGENTS.md`. Step 2 decides.
