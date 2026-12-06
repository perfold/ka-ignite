"""
- records a voice note from the earbuds' mic into data/inbox/, where pipeline/worker.py picks it up
- start() runs pw-record (pipewire's recorder) as its own process, into data/inbox/recording/<time>.wav.
  stop() ends it and moves the file up into data/inbox/, so the worker never reads half a recording
- connect() brings the earbuds back if they dropped (bluetoothctl) and waits for their mic to show up,
  because pw-record quietly records silence from another source if the earbuds' mic isn't there
- live() waits until the mic actually sends sound (about a second after start), so the beep comes after that
- the earbuds' address is in data/earbuds, one line, e.g. 24:B2:31:F3:32:1E. no file: the computer's default mic
- screen/show.py calls these on the white button and does the beeps, since only one program can hold the buttons
- try it from the repo root: uv run python -m pipeline.record [seconds]   (default 5, then prints the file)
"""

import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
INBOX = DATA_DIR / "inbox"
RECORDING = INBOX / "recording"  # the worker only looks at data/inbox/ itself, not in here
LOG = RECORDING / "pw-record.log"  # what pw-record said last time, for when a recording comes out empty
EARBUDS = DATA_DIR / "earbuds"
STATE = DATA_DIR / "state"
MIN_BYTES = 44 + 16000 * 2 // 2  # wav header plus half a second of 16 khz 16-bit audio: shorter is a slip
CONNECT_S = 10  # how long connecting the earbuds may take before giving up
LIVE_S = 3  # how long to wait for the earbuds' mic to start sending sound


def earbuds_address() -> str | None:
    try:
        return EARBUDS.read_text().strip() or None
    except FileNotFoundError:
        return None


# how pipewire names the earbuds' mic, e.g. bluez_input.24:B2:31:F3:32:1E
def source_name(address: str) -> str:
    return f"bluez_input.{address}"


def mic_ready(address: str) -> bool:
    out = subprocess.run(["pactl", "list", "short", "sources"], capture_output=True, text=True, timeout=5).stdout
    return source_name(address) in out


def connected(address: str) -> bool:
    out = subprocess.run(["bluetoothctl", "info", address], capture_output=True, text=True, timeout=5).stdout
    return "Connected: yes" in out


# true once the earbuds are connected and their mic is there, false if that didn't happen in CONNECT_S
def connect(address: str) -> bool:
    end = time.monotonic() + CONNECT_S
    try:
        if not connected(address):
            subprocess.run(["bluetoothctl", "connect", address], capture_output=True, timeout=CONNECT_S)
        while time.monotonic() < end:  # the mic shows up a moment after the connection
            if mic_ready(address):
                return True
            time.sleep(0.3)
    except (FileNotFoundError, subprocess.TimeoutExpired):  # no bluetooth tools here, or they hung
        pass
    return False


# the same word file the screen reads: ready, recording, working or missed. temp file then rename
def write_state(word: str) -> None:
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(word + "\n")
    tmp.replace(STATE)


# starts recording 16 khz mono, the format speech-to-text wants. returns the process and where it writes
def start(address: str | None) -> tuple[subprocess.Popen, Path]:
    RECORDING.mkdir(parents=True, exist_ok=True)
    path = RECORDING / f"{datetime.now():%Y-%m-%dT%H-%M-%S}.wav"  # the worker takes the note's time from this
    target = ["--target", source_name(address)] if address else []
    cmd = ["pw-record", *target, "--rate", "16000", "--channels", "1", "--format", "s16", str(path)]
    with LOG.open("w") as log:  # a file, not a pipe: a full pipe nobody reads would freeze the recording
        return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=log), path


# true once the recording holds a sample that isn't exactly zero. earbuds take about a second to switch from
# music to call mode, and until then pw-record writes pure zeros: a word said in that time is lost.
# the beep waits for this, so "talk after the beep" really means the mic is on
def live(path: Path, timeout: float = LIVE_S) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            data = b""
        start = data.find(b"data") + 8  # the samples start after the wav header's data chunk label and size
        if start >= 8 and data[start:].strip(b"\0"):  # any byte that isn't zero is a sample that isn't
            return True
        time.sleep(0.05)
    return False


# ends the recording and hands the file to the worker. none if it's too short to be a note (a slip of the finger)
def stop(proc: subprocess.Popen, path: Path) -> Path | None:
    if proc.poll() is None:
        proc.send_signal(signal.SIGINT)  # like ctrl+c: pw-record finishes the wav header
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    if not path.exists() or path.stat().st_size < MIN_BYTES:
        path.unlink(missing_ok=True)
        return None
    done = INBOX / path.name
    path.replace(done)  # same folder tree, so the move is instant and the worker sees a finished file
    return done


def main():
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 5
    address = earbuds_address()
    if address and not connect(address):
        sys.exit(f"couldn't reach the earbuds at {address}. take them out of the case, or check data/earbuds")
    print(f"recording {seconds:g} s from {source_name(address) if address else 'the default mic'}")
    proc, path = start(address)
    print("talk now" if live(path) else "the mic sent no sound in time, recording anyway")
    time.sleep(seconds)
    done = stop(proc, path)
    if done is None:
        sys.exit(f"nothing recorded. pw-record said: {LOG.read_text().strip() or 'nothing'}")
    print(f"saved {done.relative_to(ROOT)}, the worker picks it up from there")


if __name__ == "__main__":
    main()
