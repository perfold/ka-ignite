# TAKT

hands-free voice notes for tradespeople: speak a short note on the job, get a structured record and an end-of-day report. everything runs on the device, no cloud.

## Demo

https://github.com/user-attachments/assets/b6011e88-1a8b-4dca-9cf6-f7f17a411c98

29 seconds: the real device, filmed on 6 december 2026, then the laptop view and the work report as screen captures.

## Background

built as a prototype at the [ka:ignite](https://ka-ignite.de/) hardware hackathon, held at KIT Nova in Karlsruhe, starting 4 december 2026. a team of four built it for the hackathon's edge ai challenge: speech-to-text and the language model run on the Raspberry Pi itself, with no cloud and no internet.

the device was last run on 6 december 2026.

## How it works

press talk and speak into the bluetooth earbuds -> speech-to-text -> small language model -> structured records -> confirm each one on the device -> daily report, sent to a laptop over bluetooth

- speech-to-text: moonshine (default) or whisper base.en
- language model: lfm2.5-1.2b-instruct, which can only answer with json that fits the record types (material, time, issue)
- every model step prints how long it took on the device, e.g. `asr: 412 ms`
- all parts share one sqlite file, `data/notes.db`. the table is in `shared/schema.sql`, the rules in `AGENTS.md`

## Using the device

| do this | it does |
|---|---|
| white button, nothing on the screen | starts recording. the buzzer beeps once when the earbuds' mic is live |
| white button again | stops recording. the buzzer beeps twice, then the screen says working |
| black button | saves the record on the screen |
| white button while a record is on the screen | discards it (the row stays in the database as rejected) |
| hold both buttons for 2 s | writes the day's report and sends it to the laptop |

a recording stops by itself after 2 minutes. if no speech was heard, the screen says "didn't catch that".

## Hardware

- Raspberry Pi 5 (8 GB) with a 30 mm fan
- 1.8" TFT screen (Joy-IT RB-TFT1.8)
- two buttons: white (talk) and black (ok)
- passive buzzer (Joy-IT KY-006) in the case, for the beeps
- bluetooth earbuds as the mic, using their hands-free profile at 16 kHz (tested with soundcore V20i)
- 3d-printed belt case, see `docs/3d-print/v5/`

## Repo layout

```
shared/     record schema and database setup
pipeline/   audio in -> pending record: recording from the earbuds, speech-to-text, language model
screen/     screen, both buttons and the buzzer on the device
outputs/    note summaries, reports, bluetooth to the laptop, laptop view
system/     pi setup and the services that start everything on boot
docs/       case design (3d-print/, current version in v5/) and build plan (build/)
```

not in git: `data/` (database, audio, reports, logs, and the earbuds' and laptop's bluetooth addresses) and `models/` (downloaded on first run).

## Setup

### On a laptop, to develop

```bash
uv run python -m outputs.fake           # demo notes, no models needed
uv run python -m screen.show            # the device screen drawn to data/screen.png. in the terminal: enter = ok, d + enter = talk, s + enter = send
uv run python -m outputs.report         # the day's report in data/reports/<day>/, open takt-<day>.html
uv run python -m pipeline.run some.wav  # a voice note through both models. downloads them into models/ the first time
```

### On the pi

1. turn on spi for the screen: add `dtparam=spi=on` to `/boot/firmware/config.txt`, then reboot.
2. bluetooth file sending and start on boot: `sudo bash system/setup-root.sh`.
3. audio from the earbuds:

   ```bash
   sudo apt install pipewire wireplumber pipewire-pulse libspa-0.2-bluetooth pulseaudio-utils fonts-dejavu-core
   mkdir -p ~/.config/wireplumber/wireplumber.conf.d
   printf 'wireplumber.profiles = {\n  main = {\n    monitor.bluez.seat-monitoring = disabled\n  }\n}\n' \
     > ~/.config/wireplumber/wireplumber.conf.d/80-bluetooth-headless.conf
   ```

   the config file lets the earbuds connect when nobody is logged in at a desktop.
4. copy the repo to `~/ka-ignite`. the services expect it there.
5. while online, download the packages and models: `uv sync`, then `uv run python -m pipeline.worker` until it says it's watching `data/inbox/`, then ctrl+c. after that everything runs offline.
6. pair the earbuds with `bluetoothctl` (`scan on`, `pair <address>`, `trust <address>`), then save the address: `echo <address> > data/earbuds`.
7. pair the laptop and send once by hand, which saves its address in `data/laptop`: `uv run python -m outputs.send <laptop address>`. the steps for each laptop system are at the top of `outputs/send.py`.
8. install and start the services (screen and buttons, pipeline worker, summaries): `bash system/install.sh`. run it again after copying new code. logs go to `data/logs/`.

### On the laptop that receives the reports

- mac or windows: turn on receiving files over bluetooth (details in `outputs/send.py`).
- linux: `uv run --no-project python outputs/receive.py` receives each report and opens it in the browser.

## Tests

```bash
uv run python -m pipeline.test_clean
uv run python -m pipeline.test_record
uv run python -m screen.test_show
uv run python -m outputs.test_outputs
```
