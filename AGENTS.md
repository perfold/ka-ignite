# AGENTS.md

Instructions for coding agents working in this repo. Read this before changing anything.

## Project

A wearable prototype for tradespeople. The worker speaks a short note ("need two more boxes of 6x60 screws", "bathroom tiling done, three and a half hours"). The device turns it into a structured record, the worker confirms it with a button, and confirmed records become an end-of-day report.

There is no screen on the device. The worker interacts through the mic, one button and the camera. Don't build display UI for the device; screens only exist on the laptop dashboard.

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
| `device/`   | hardware access on the Pi: mic, button, camera                                            |
| `outputs/`  | confirm flow, daily report, order list, office dashboard                                  |
| `eval/`     | test notes, benchmarks, accuracy scoring                                                  |

## The contract: records

All parts talk through one SQLite file, `data/notes.db`, table `records`. There is no networking between parts on the Pi. Until `shared/schema.sql` exists, this table is the source of truth.

| field          | type          | notes                                                           |
| -------------- | ------------- | --------------------------------------------------------------- |
| `id`           | text, primary | timestamp-based, e.g. `2026-12-05T10:42:13-001`                 |
| `job`          | text          | current job id, e.g. `miller-bathroom`                          |
| `type`         | text          | `material`, `time` or `issue`                                   |
| `item`         | text          | material only                                                   |
| `quantity`     | real          | material only                                                   |
| `unit`         | text          | material only, e.g. `box`, `pcs`, `m`                           |
| `hours`        | real          | time only                                                       |
| `description`  | text          | time and issue                                                  |
| `transcript`   | text          | raw speech-to-text output                                       |
| `photo`        | text          | path relative to `data/`, e.g. `photos/2026-12-05T10-42-13.jpg` |
| `vision_label` | text          | optional label from the image model                             |
| `status`       | text          | `pending` or `confirmed`                                        |
| `created_at`   | text          | ISO 8601, local time                                            |

Flow:

- `pipeline/` inserts records with status `pending`.
- Pressing the button confirms the newest pending record and sets it to `confirmed`.
- Records not confirmed on the spot stay `pending`. The dashboard lists them for end-of-day review.
- Reports read only `confirmed` records.
- Photos go in `data/photos/`. The camera is a Joy-IT RB-Camera_JT-V2-120 (Sony IMX219, 120° wide angle, fixed focus) on the Pi's camera port. Use `picamera2`.
- Fields a record type doesn't use stay `NULL`.

Changing the schema needs agreement from the whole team. Never change it on your own: tell your user what you need and why.

## Measure every model step

This project reports on-device timings. Every model step (wake word, voice activity detection, speech-to-text, LLM, image model) prints how long it took in milliseconds, e.g. `asr: 412 ms`. Keep benchmark scripts and results in `eval/`.

## Style

- Small, readable modules. Each script runs with `uv run`.
- Check prerequisites at startup (mic present, model downloaded, database exists) and fail early.
- Error messages in plain English: what went wrong and how to fix it.
- Text the worker hears or reads (spoken prompts, reports, dashboard) is short, plain and lowercase.
