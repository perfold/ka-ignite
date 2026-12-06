"""
- checks pipeline/record.py with fake pw-record, bluetoothctl and pactl, so it runs on any computer
- a recording ends up in data/inbox/ as a whole wav, a slip shorter than half a second is dropped,
  connect() says yes only once the earbuds' mic is there, and gives up in time when it never comes
- temporary folders, never touches data/
- run from the repo root: uv run python -m pipeline.test_record
"""

import os
import sys
import tempfile
import time
import wave
from pathlib import Path

from pipeline import record

# writes a 16 khz wav a tenth of a second at a time until ctrl+c, like pw-record. pure zeros for the first
# FAKE_SILENT_S seconds, like earbuds still switching from music to call mode
FAKE_PW_RECORD = """
import os, signal, sys, time, wave
f = open(sys.argv[-1], "wb")
w = wave.open(f, "wb")
w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
stop = []
signal.signal(signal.SIGINT, lambda *_: stop.append(1))
silent_until = time.monotonic() + float(os.environ.get("FAKE_SILENT_S", "0"))
while not stop:
    w.writeframes((b"\\0\\0" if time.monotonic() < silent_until else b"\\x01\\x00") * 1600)
    f.flush()
    time.sleep(0.1)
w.close()
f.close()
"""
FAKE_BLUETOOTHCTL = 'if [ "$1 $2" = "info AA:BB" ]; then echo "\tConnected: yes"; else echo "\tConnected: no"; fi\n'
FAKE_PACTL = 'echo "79\tbluez_input.AA:BB\tPipeWire\ts16le 1ch 16000Hz\tSUSPENDED"\n'


def fake(bin_dir: Path, name: str, body: str, python=False) -> None:
    path = bin_dir / name
    path.write_text((f"#!{sys.executable}\n" if python else "#!/bin/sh\n") + body)
    path.chmod(0o755)


def main():
    tmp = Path(tempfile.mkdtemp())
    record.INBOX, record.RECORDING = tmp / "inbox", tmp / "inbox" / "recording"
    record.LOG, record.EARBUDS, record.STATE = record.RECORDING / "pw-record.log", tmp / "earbuds", tmp / "state"
    record.CONNECT_S = 1
    bin_dir = tmp / "bin"
    bin_dir.mkdir()
    fake(bin_dir, "pw-record", FAKE_PW_RECORD, python=True)
    fake(bin_dir, "bluetoothctl", FAKE_BLUETOOTHCTL)
    fake(bin_dir, "pactl", FAKE_PACTL)
    os.environ["PATH"] = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"

    assert record.earbuds_address() is None, "no data/earbuds: the default mic"
    record.EARBUDS.write_text("AA:BB\n")
    assert record.earbuds_address() == "AA:BB"
    assert record.connect("AA:BB"), "connected and the mic is there"
    start = time.monotonic()
    assert not record.connect("CC:DD"), "never connects: must say no"
    assert time.monotonic() - start < record.CONNECT_S + 2, "and give up in time"

    proc, path = record.start("AA:BB")
    assert path.parent == record.RECORDING, "recording goes in the subfolder the worker doesn't read"
    time.sleep(1.2)
    done = record.stop(proc, path)
    assert done == record.INBOX / path.name and done.exists() and not path.exists(), done
    with wave.open(str(done)) as w:
        assert w.getframerate() == 16000 and w.getnframes() / 16000 >= 0.9, w.getnframes()

    proc, path = record.start("AA:BB")
    time.sleep(0.2)  # a double tap
    assert record.stop(proc, path) is None and not path.exists(), "a slip shorter than half a second is dropped"
    assert sorted(p.name for p in record.INBOX.glob("*.wav")) == [done.name], "only the real note reaches the worker"

    os.environ["FAKE_SILENT_S"] = "0.6"  # earbuds still switching modes: zeros first
    time.sleep(1)  # a new second, so this recording gets its own file name
    proc, path = record.start("AA:BB")
    start = time.monotonic()
    assert record.live(path), "the mic comes on"
    assert time.monotonic() - start >= 0.4, "live() must wait for real sound, not just for the file"
    record.stop(proc, path)
    os.environ["FAKE_SILENT_S"] = "30"  # a mic that never comes on
    time.sleep(1)
    proc, path = record.start("AA:BB")
    assert not record.live(path, timeout=0.5), "no sound: say so instead of waiting forever"
    record.stop(proc, path)

    record.write_state("recording")
    assert record.STATE.read_text() == "recording\n"
    print("ok")


if __name__ == "__main__":
    main()
