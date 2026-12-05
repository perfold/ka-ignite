# ka-ignite

hands-free voice notes for tradespeople: speak a short note on the job, get a structured record and an end-of-day report. everything runs on the device, no cloud.

## How it works

press talk and speak -> speech-to-text -> small language model -> structured records -> confirm each one on the device -> daily report, sent to a laptop over bluetooth

## Hardware

- Raspberry Pi 5 (8 GB) with a 30 mm fan
- 1.8" TFT screen (Joy-IT RB-TFT1.8)
- two buttons: talk and ok
- buzzer (KY-006)
- analog mic on the collar (DFRobot DFR0034), read by a Raspberry Pi Pico 2 WH and sent to the Pi over serial
- 3d-printed belt case, see `docs/3d-print/`

## Repo layout

```
shared/     record schema
pipeline/   audio in -> pending record
device/     talk button, buzzer, pico firmware and audio link
screen/     screen and ok button on the device
outputs/    reports, bluetooth to the laptop, laptop view
eval/       test notes, benchmarks, scoring
docs/       case design (3d-print/) and build plan (build/)
```

## Setup

Coming soon (Python + uv).
