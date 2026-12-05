# AGENTS.md

Instructions for coding agents working in this repo. Read this before changing anything.

## Project

A wearable prototype for tradespeople. The worker speaks a short note ("need two more boxes of 6x60 screws", "bathroom tiling done, three and a half hours"). The device turns it into structured records, someone reviews and confirms them on the dashboard, and confirmed records become an end-of-day report.

The worker uses the device through:

- **Button:** press once to start recording, press again to stop. Recording also stops on its own after a few seconds of silence, picked up by the voice activity detector.
- **Vibration motor:** buzzes once when recording starts and twice when it stops, so the worker knows without looking.
- **LED:** on while recording.
- **Screen:** a Joy-IT RB-TFT1.8 (1.8 inch colour TFT, 128x160 pixels, ST7735R controller, SPI, 3.3 V). Shows what the device is doing (ready, recording, working) and the records from the last note. Reviewing and confirming still happen on the dashboard, not on the device.
- **Mic:** an analog mic (DFRobot Analog Sound Sensor V2.2, DFR0034) read by a Raspberry Pi Pico 2 W, which passes the audio to the Pi over USB, since the Pi 5 has no analog input. Planned, not confirmed yet.
- **Camera:** photos attached to a note, see Flow below.

There is no speaker.

Target hardware is a Raspberry Pi 5 (8 GB, arm64). This is a hackathon prototype: prefer simple, working code over abstractions.

## Hard rules

- **Offline only.** Everything must run on the Pi 5 with no network. No cloud APIs or hosted models at runtime. Downloading models during setup is fine.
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
| `device/`   | hardware access on the Pi: mic (through the Pico), button, LED, vibration motor, camera   |
| `screen/`   | the screen on the device: shows the device state and the last note's records              |
| `outputs/`  | review and confirm on the dashboard, daily report, order list                             |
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
- The dashboard review in `outputs/` confirms, edits or deletes rows. Reports read only `confirmed` rows.
- Audio goes in `data/audio/`, photos in `data/photos/`. The camera is a Joy-IT RB-Camera_JT-V2-120 (Sony IMX219, 120° wide angle, fixed focus) on the Pi's camera port. Use `picamera2`.
- Fields a record type doesn't use stay `NULL`.

Using the database:

- Get a connection with `from shared.db import connect`. It creates the database and table if they don't exist yet.
- Writes are only saved after `conn.commit()` (or inside a `with conn:` block). Closing without it silently drops them.
- Run scripts from the repo root as modules so imports work, e.g. `uv run python -m shared.db`.
- The database uses WAL mode, so one process can write while another reads.

Changing the schema needs agreement from the whole team. Never change it on your own: tell your user what you need and why.

## The screen

- `screen/` only reads. It never writes to `records`.
- The last note's records are the rows with the newest `note_id`.
- How `pipeline/` tells the screen the live state (ready, recording, working) isn't decided yet. Until it is, build against fake states.

## Hardware

- The old `RPi.GPIO` library doesn't work on the Pi 5. Use `gpiozero` for pins, and check that any hardware library supports the Pi 5 before building on it.
- Screen wiring, from Joy-IT's manual: VCC to 3.3 V, GND to GND, SCL to GPIO 11 (SCLK), SDA to GPIO 10 (MOSI), RS/DC to GPIO 25, RES to GPIO 24, CS to GPIO 8 (CE0).
- SPI has to be turned on first (`sudo raspi-config`, Interface Options, SPI). That needs sudo, so ask your user to do it.
- Joy-IT's example code uses `adafruit-circuitpython-rgb-display`. Add it with `uv add`, not pip.
- GPIO 8, 10, 11, 24 and 25 belong to the screen. Use other pins for the button, LED and vibration motor, and list them here once they're wired.
- Mic (DFRobot Analog Sound Sensor V2.2): worked out from its schematic, not tested on hardware yet. It outputs the real sound wave (electret mic, two LM358 stages, gain about 300), but centred on 0 V, and the Pico's ADC only reads 0 to 3.3 V. Wire it like this:
  - VCC to the Pico's VBUS (5 V from USB). At 3.3 V the LM358 can't swing far enough and clips almost at once.
  - GND to the Pico's GND.
  - A 10 kΩ resistor from the Pico's 3V3 to the signal wire. With the board's own 10 kΩ to ground, this moves the centre to about 1.65 V.
  - A 1 kΩ resistor in series from the signal wire into GP26 (ADC0), so loud peaks can't push current into the pin.
- The Pico has to sample at a steady rate, which means DMA in C or Arduino code, not a Python loop. Sample faster than needed (e.g. 48 kHz) and filter down to 16 kHz on the Pi, since the board has no filter for high frequencies.
- Record one clip through the mic and run `pipeline/transcribe.py` on it before building more around it. The gain is fixed, so test at the distance the device will be worn.

## Measure every model step

This project reports on-device timings. Every model step (wake word, voice activity detection, speech-to-text, LLM, image model) prints how long it took in milliseconds, e.g. `asr: 412 ms`. Keep benchmark scripts and results in `eval/`.

## Style

- Small, readable modules. Each script runs with `uv run`.
- Check prerequisites at startup (mic present, model downloaded, database exists) and fail early.
- Error messages in plain English: what went wrong and how to fix it.
- Text the worker hears or reads (screen, spoken prompts, reports, dashboard) is short, plain and lowercase.
