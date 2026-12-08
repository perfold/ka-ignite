# AGENTS.md

Instructions for coding agents working in this repo. Read this before changing anything.

## Project

TAKT is a wearable prototype for tradespeople. The worker speaks a short note ("need two more boxes of 6x60 screws", "bathroom tiling done, three and a half hours"). The device turns it into structured records, the worker confirms each one on the device, and confirmed records become an end-of-day report that goes to a laptop over Bluetooth.

The worker uses the device through:

- **Talk button (white cap):** with no record on the screen, press once to start recording and again to stop. A forgotten recording stops by itself after 2 minutes. With a record on the screen, it discards that record instead.
- **OK button (black cap):** confirms the record shown on the screen.
- **Both buttons held for 2 s:** writes the day's report and sends it to the laptop over Bluetooth.
- **Buzzer (Joy-IT KY-006, passive):** one beep when recording starts (once the earbuds' mic is really on), two when it stops, one long beep when recording can't start (earbuds not connected).
- **Screen:** a Joy-IT RB-TFT1.8 (1.8 inch colour TFT, 128x160 pixels, ST7735R controller, SPI, 3.3 V). Shows what the device is doing (ready, recording, working) and each new record, which the worker confirms with OK or discards with talk.
- **Mic:** Bluetooth earbuds (tested with soundcore V20i), using their hands-free mic at 16 kHz mono. `pipeline/record.py` records them with PipeWire's `pw-record`. Their Bluetooth address is in `data/earbuds`.

Everything is saved and processed on the device. Finished reports go to a laptop over Bluetooth, which acts as the central workstation where they are viewed.

There is no speaker, LED, camera, heatsink or AI HAT in this version, only a 30 mm fan. The case, parts and wiring are in `docs/3d-print/v5/README.md`, the build order in `docs/build/README.md`, setup in `README.md`.

Target hardware is a Raspberry Pi 5 (8 GB, arm64). This is a hackathon prototype: prefer simple, working code over abstractions.

## Hard rules

- **Offline only.** Everything must run on the Pi 5 with no network. No cloud APIs or hosted models at runtime. Downloading models during setup is fine. The only links off the device are Bluetooth: the earbuds for audio, and the workstation laptop for finished reports.
- **arm64 Linux.** Avoid dependencies that only work on x86 or need CUDA. Develop on a laptop, but make sure each dependency installs on a Pi 5.
- **Python 3.11+ with uv.** Add dependencies with `uv add`, run with `uv run`, commit `uv.lock`. No pip, no `requirements.txt`.
- **Paths:** use `pathlib.Path`, resolved from the repo root, not the current working directory.
- **Nothing big or private in git.** No model weights, audio, photos or databases. Keep them under `data/` or `models/`, make sure `.gitignore` covers both, and add a script that downloads or creates them.
- **No secrets** in code or commits.
- **Stay in your folder.** Only change files in the folder you were asked to work on. If a change elsewhere is needed, stop and tell your user instead.

## Layout

| folder      | does                                                                                                   |
| ----------- | ------------------------------------------------------------------------------------------------------ |
| `shared/`   | the record schema (`schema.sql`) and `db.py`, used by every part                                       |
| `pipeline/` | audio in -> pending record: recording from the earbuds, speech-to-text, LLM, the worker service        |
| `screen/`   | screen, both buttons and the buzzer: shows the device state and each new record, OK confirms it        |
| `outputs/`  | note summaries, daily report and sheets, sending them to the laptop over Bluetooth, the laptop view    |
| `system/`   | Pi setup scripts and the services that start the screen, worker and summaries on boot                 |
| `eval/`     | test notes, benchmarks, accuracy scoring (not created yet)                                             |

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
| `status`       | text          | `pending`, `confirmed` or `rejected`                               |
| `created_at`   | text          | ISO 8601, local time                                               |

Flow:

- `pipeline/` inserts rows with status `pending` and never changes them afterwards.
- One recording can give several rows ("two boxes of screws and ten wall plugs"). They share a `note_id`.
- If the language model can't make sense of a note, `pipeline/` still inserts one row with type `unknown` and the transcript, so nothing is lost.
- The worker confirms a row on the device with the OK button, and `screen/` sets its status to `confirmed`. The talk button discards it instead: `screen/` sets `rejected` and the row stays, so nothing is lost. Reports read only `confirmed` rows. Fixing a wrong record on the device isn't built: discard it and record the note again.
- Audio goes in `data/audio/`. This version has no camera, so `photo` and `vision_label` stay `NULL`.
- Fields a record type doesn't use stay `NULL`.
- `outputs/summarize.py` writes each note's summary, screen points and to-dos to `data/notes/<note_id>.json`, outside the database, so the schema stays as it is.

Using the database:

- Get a connection with `from shared.db import connect`. It creates the database and table if they don't exist yet.
- Writes are only saved after `conn.commit()` (or inside a `with conn:` block). Closing without it silently drops them.
- Run scripts from the repo root as modules so imports work, e.g. `uv run python -m shared.db`.
- The database uses WAL mode, so one process can write while another reads.

Changing the schema needs agreement from the whole team. Never change it on your own: tell your user what you need and why.

## The screen

- `screen/` reads `records`. Its only writes are setting `status` to `confirmed` (OK) or `rejected` (talk).
- The last note's records are the rows with the newest `note_id`.
- Only one program can hold the buttons, so recording runs inside `screen/show.py`, which calls `pipeline/record.py`.
- The live state is one word in `data/state`: `ready`, `recording`, `working` or `missed`. No file means `ready`. `screen/` writes `recording` when a recording starts, then `working` when it stops (`missed` for a slip under half a second). `pipeline/worker.py` writes `working` while it handles a note, then `ready`, or `missed` when it heard no speech.

## Hardware

- The old `RPi.GPIO` library doesn't work on the Pi 5. Use `gpiozero` for pins, and check that any hardware library supports the Pi 5 before building on it.
- Pins are final and listed in the Wiring table of `docs/3d-print/v5/README.md`. The GPIO numbers code uses: talk button GPIO 6, OK button GPIO 5, buzzer GPIO 13 (passive, so it needs a tone, e.g. `gpiozero.TonalBuzzer`), screen DC GPIO 25 and RES GPIO 24 on SPI0 with CE0.
- SPI has to be turned on first (`dtparam=spi=on` in `/boot/firmware/config.txt`). That needs sudo, so ask your user to do it.
- The screen code uses `adafruit-circuitpython-rgb-display`, as in Joy-IT's example. Add packages with `uv add`, not pip.
- Mic: the earbuds' hands-free mic needs PipeWire with Bluetooth support, plus a WirePlumber setting so it works without a desktop login (step 3 of the Pi setup in `README.md`). `pw-record` quietly records silence from another source when the earbuds' mic isn't there, so `pipeline/record.py` waits for it before recording.
- Speech-to-text is clearly worse on earbud audio than on phone clips. Test changes on clips recorded through the earbuds (`uv run python -m pipeline.record`), not only on phone recordings.
- Cooling is only the fan. With it alone the Pi reached 85 °C within 40 s of language model load and slowed itself down, so measure timings on the Pi, not the laptop.
- The device last ran on 6 December 2026. Anything changed after that hasn't run on the hardware.

## Measure every model step

This project reports on-device timings. Every model step (speech-to-text, LLM, note summaries) prints how long it took in milliseconds, e.g. `asr: 412 ms`. Keep benchmark scripts and results in `eval/`.

## Style

- Small, readable modules. Each script runs with `uv run`.
- Check prerequisites at startup (mic present, model downloaded, database exists) and fail early.
- Error messages in plain English: what went wrong and how to fix it.
- Text the worker hears or reads (screen, reports, laptop view) is short, plain and lowercase.
