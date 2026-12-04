# ka-ignite

hands-free voice notes for tradespeople: speak a short note on the job, get a structured record and an end-of-day report. everything runs on the device, no cloud.

## How it works

press the button or say the wake word -> record -> speech-to-text -> small language model -> structured record -> confirm with the button -> daily report

## Hardware

- Raspberry Pi 5 (8 GB) with active cooler
- USB microphone
- push button
- camera: Joy-IT RB-Camera_JT-V2-120 (8 MP Sony IMX219, 120° wide angle, CSI)
- optional: Arduino Nano ESP32, Raspberry Pi Pico 2 W

## Repo layout

```
shared/     record schema
pipeline/   audio in -> pending record
device/     mic, button and camera access on the Pi
outputs/    confirm flow, reports, dashboard
eval/       test notes, benchmarks, scoring
```

## Setup

Coming soon (Python + uv).
