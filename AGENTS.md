# AGENTS.md

Instructions for coding agents working in this repo. Read this before changing anything.

## Project

A wearable prototype for tradespeople. The worker speaks a short note ("need two more boxes of 6x60 screws", "bathroom tiling done, three and a half hours"). The device turns it into structured records, the worker confirms each one on the device, and confirmed records become an end-of-day report that goes to a laptop over Bluetooth.

The worker uses the device through:

- **Talk button (red):** press once to start recording, press again to stop. Recording also stops on its own after a few seconds of silence, picked up by the voice activity detector.
- **OK button (white):** confirms the record shown on the screen.
- **Buzzer (KY-006):** one beep when recording starts and two when it stops, plus beeps for new record, saved and error.
- **Screen:** a Joy-IT RB-TFT1.8 (1.8 inch colour TFT, 128x160 pixels, ST7735R controller, SPI, 3.3 V). Shows what the device is doing (ready, recording, working) and each new record, which the worker confirms with OK.
- **Mic:** an analog mic (DFRobot Analog Sound Sensor V2.2, DFR0034) in a pod on the collar. A Raspberry Pi Pico 2 WH reads it and sends the audio to the Pi over serial wires (UART), since the Pi 5 has no analog input.

Everything is saved and processed on the device. Finished reports go to a laptop over Bluetooth, which acts as the central workstation where they are viewed.

There is no speaker, LED, camera or AI HAT in this version. The case, parts and wiring are in `docs/3d-print/README.md`, the build order in `docs/build/README.md`.

Target hardware is a Raspberry Pi 5 (8 GB, arm64). This is a hackathon prototype: prefer simple, working code over abstractions.

## Hard rules

- **Offline only.** Everything must run on the Pi 5 with no network. No cloud APIs or hosted models at runtime. Downloading models during setup is fine. The only link off the device is Bluetooth to the workstation laptop, for finished reports.
- **arm64 Linux.** Avoid dependencies that only work on x86 or need CUDA. Develop on a laptop, but make sure each dependency installs on a Pi 5.
- **Python 3.11+ with uv.** Add dependencies with `uv add`, run with `uv run`, commit `uv.lock`. No pip, no `requirements.txt`.
- **Paths:** use `pathlib.Path`, resolved from the repo root, not the current working directory.
- **Nothing big or private in git.** No model weights, audio, photos or databases. Keep them under `data/` or `models/`, make sure `.gitignore` covers both, and add a script that downloads or creates them.
- **No secrets** in code or commits.
- **Stay in your folder.** Only change files in the folder you were asked to work on. If a change elsewhere is needed, stop and tell your user instead.

## Layout

| folder      | does                                                                                      |
| ----------- | ----------------------------------------------------------------------------------------- |
| `shared/`   | the record schema (`schema.sql`), used by every part                                      |
| `pipeline/` | audio in -> pending record: wake word, voice activity detection, speech-to-text, LLM     |
| `device/`   | hardware on the device: talk button, buzzer, Pico firmware and the serial audio link      |
| `screen/`   | screen and OK button: shows the device state and each new record, OK confirms it          |
| `outputs/`  | daily report and order list, sending them to the laptop over Bluetooth, the laptop view   |
| `eval/`     | test notes, benchmarks, accuracy scoring                                                  |

## The contract: records

All parts talk through one SQLite file, `data/notes.db`, table `records`. There is no networking between parts on the Pi. `shared/schema.sql` is the source of truth; the table below is a summary.

| field          | type          | notes                                                              |
| -------------- | ------------- | ------------------------------------------------------------------ |
| `id`           | text, primary | `note_id` plus item number, e.g. `2026-12-05T10-42-13-1`           |
| `note_id`      | text          | same for every row from one recording                              |
| `job`          | text          | customer site if the worker said it, else `NULL`, set during review |
| `type`         | text          | `material`, `time`, `issue` or `unknown`                           |
| `item`         | text          | material only                                                      |
| `quantity`     | real          | material only                                                      |
| `unit`         | text          | material only, e.g. `box`, `pcs`, `m`                              |
| `hours`        | real          | time only                                                          |
| `description`  | text          | time and issue                                                     |
| `transcript`   | text          | exactly what speech-to-text heard                                  |
| `audio`        | text          | path relative to `data/`, e.g. `audio/2026-12-05T10-42-13.wav`     |
| `photo`        | text          | path relative to `data/`, e.g. `photos/2026-12-05T10-42-13.jpg`    |
| `vision_label` | text          | optional label from the image model                                |
| `asr_ms`       | integer       | speech-to-text time on the device                                  |
| `llm_ms`       | integer       | language model time on the device                                  |
| `status`       | text          | `pending` or `confirmed`                                           |
| `created_at`   | text          | ISO 8601, local time                                               |

Flow:

- `pipeline/` inserts rows with status `pending` and never changes them afterwards.
- One recording can give several rows ("two boxes of screws and ten wall plugs"). They share a `note_id`.
- If the language model can't make sense of a note, `pipeline/` still inserts one row with type `unknown` and the transcript, so nothing is lost.
- The worker confirms a row on the device with the OK button, and `screen/` sets its status to `confirmed`. Reports read only `confirmed` rows. How to fix or delete a wrong record isn't decided yet.
- Audio goes in `data/audio/`. This version has no camera, so `photo` and `vision_label` stay `NULL`.
- Fields a record type doesn't use stay `NULL`.

Using the database:

- Get a connection with `from shared.db import connect`. It creates the database and table if they don't exist yet.
- Writes are only saved after `conn.commit()` (or inside a `with conn:` block). Closing without it silently drops them.
- Run scripts from the repo root as modules so imports work, e.g. `uv run python -m shared.db`.
- The database uses WAL mode, so one process can write while another reads.

Changing the schema needs agreement from the whole team. Never change it on your own: tell your user what you need and why.

## The screen

- `screen/` reads `records`. Its only write is setting `status` to `confirmed` when the worker presses OK.
- The last note's records are the rows with the newest `note_id`.
- How `pipeline/` tells the screen the live state (ready, recording, working) isn't decided yet. Until it is, build against fake states.

## Hardware

- The old `RPi.GPIO` library doesn't work on the Pi 5. Use `gpiozero` for pins, and check that any hardware library supports the Pi 5 before building on it.
- Pins are final and listed in the Wiring table of `docs/3d-print/README.md`. The GPIO numbers code uses: talk button GPIO 6, OK button GPIO 5, buzzer GPIO 13 (passive, so it needs a tone, e.g. `gpiozero.TonalBuzzer`), screen DC GPIO 25 and RES GPIO 24 on SPI0 with CE0, Pico link on UART0 (`/dev/ttyAMA0`, GPIO 14 and 15).
- SPI and UART have to be turned on first (`dtparam=spi=on` and `dtparam=uart0=on` in `/boot/firmware/config.txt`). That needs sudo, so ask your user to do it.
- Joy-IT's example code for the screen uses `adafruit-circuitpython-rgb-display`. Add it with `uv add`, not pip.
- Mic (DFRobot Analog Sound Sensor V2.2): start with the wiring in `docs/3d-print/README.md`. Its schematic suggests the output sits at 0 V and the amplifier clips at 3.3 V, so it may need a 10 kΩ resistor from 3V3 OUT to the signal wire, a 1 kΩ resistor in series into GP26, and 5 V from VSYS (pin 39). VBUS has no power without a USB cable. Step 2 of `docs/build/README.md` has the check that decides. Not tested on hardware yet.
- The Pico samples at a steady rate with DMA (C or Arduino code, not a Python loop), filters and downsamples to 16 kHz, and sends 16-bit samples. The serial link at 921600 baud carries about 92 KB/s: enough for 16 kHz audio (32 KB/s), not for raw 48 kHz.
- Record one clip through the mic and run `pipeline/transcribe.py` on it before building more around it. The gain is fixed, so test at the distance the device will be worn.

## Measure every model step

This project reports on-device timings. Every model step (wake word, voice activity detection, speech-to-text, LLM) prints how long it took in milliseconds, e.g. `asr: 412 ms`. Keep benchmark scripts and results in `eval/`.

## Style

- Small, readable modules. Each script runs with `uv run`.
- Check prerequisites at startup (mic present, model downloaded, database exists) and fail early.
- Error messages in plain English: what went wrong and how to fix it.
- Text the worker hears or reads (screen, reports, laptop view) is short, plain and lowercase.
