"""
- sends the day's laptop view (data/reports/<day>/takt-<day>.html, the pdf and the csv are inside it) to the laptop
  over bluetooth: obex object push, the same as "send file" on a phone. the report is written fresh first
- on the device: hold ok for 2 s (screen/show.py). by hand: uv run python -m outputs.send [laptop address] [day]
  the address is kept in data/laptop, so it's needed once
- setup, once:
  - pi: sudo apt install bluez-obexd
  - laptop, mac: system settings > general > sharing > bluetooth sharing on,
    "when receiving items: accept and open" (the report then opens by itself)
  - laptop, windows: settings > bluetooth > send or receive files via bluetooth > receive files
  - pair them: on the laptop open the bluetooth settings (so it can be found), on the pi run bluetoothctl:
    scan on, wait for the laptop's name, pair <address>, confirm the code on both, trust <address>, quit.
    mac address: system settings > bluetooth (option-click the menu bar icon) or system_profiler SPBluetoothDataType
- talks to obexd (bluez) on the user's d-bus through busctl, which every pi with systemd has: no extra python packages
- on failure: one line "<short reason>: <how to fix>" on stderr, exit code 1. the screen shows the short reason
- run from the repo root
"""

import json
import os
import re
import subprocess
import sys
import threading
import time

from outputs import report

LAPTOP = report.ROOT / "data" / "laptop"  # the laptop's bluetooth address, one line
TIMEOUT = 120  # seconds for the whole push, with time to click "accept" on the laptop
ADDRESS = re.compile(r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$")
# busctl errors -> what the worker sees, and how to fix it
WHY = [(("org.bluez.obex", "not provided"), "obexd missing", "on the pi run: sudo apt install bluez-obexd"),
       (("org.bluez.obex", "not found"), "obexd missing", "on the pi run: sudo apt install bluez-obexd"),
       (("connect to bus",), "no session bus", "run it as the pi user that is logged in, not with sudo"),
       (("refused",), "laptop not found", "turn on bluetooth sharing on the laptop and pair it (see outputs/send.py)"),
       (("host is down",), "laptop not found", "laptop on, bluetooth on, in range?"),
       (("timed out",), "laptop not found", "laptop on, bluetooth on, in range?"),
       (("no route",), "laptop not found", "laptop on, bluetooth on, in range?"),
       (("service record",), "laptop not found", "turn on bluetooth sharing on the laptop"),
       (("forbidden",), "laptop said no", "accept the file on the laptop"),
       (("not acceptable",), "laptop said no", "accept the file on the laptop")]


class SendError(Exception):
    pass


def why(stderr):
    text = stderr.strip().lower()
    for words, short, fix in WHY:
        if all(w in text for w in words):
            return short, fix
    return "not sent", stderr.strip().splitlines()[-1] if stderr.strip() else "unknown error"


def env():  # started over ssh or from a service, the user's bus can be missing from the environment
    return {"XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}", **os.environ}


def busctl(*args):
    try:
        out = subprocess.run(["busctl", "--user", "--json=short", *args], capture_output=True, text=True,
                             timeout=60, env=env())
    except FileNotFoundError:
        raise SendError("no busctl", "bluetooth sending only works on the pi") from None
    if out.returncode:
        raise SendError(*why(out.stderr))
    return json.loads(out.stdout)["data"] if out.stdout.strip() else None


# "complete" or "error" if this line of busctl monitor is the end of our transfer, else None
def finished(line, transfer):
    if f'"{transfer}"' not in line or '"Status"' not in line:
        return None
    return next((s for s in ("complete", "error") if f'"{s}"' in line), None)


def push(path, to):
    session = busctl("call", "org.bluez.obex", "/org/bluez/obex", "org.bluez.obex.Client1", "CreateSession",
                     "sa{sv}", to, "1", "Target", "s", "opp")[0]
    # the transfer's end only shows as a signal: its object is gone right after, so asking for its status misses it
    monitor = subprocess.Popen(["busctl", "--user", "--json=short", "monitor", "org.bluez.obex"],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env())
    timer = threading.Timer(TIMEOUT, monitor.kill)
    timer.start()
    try:
        time.sleep(0.5)  # monitor listening before the transfer starts
        transfer = busctl("call", "org.bluez.obex", session, "org.bluez.obex.ObjectPush1", "SendFile",
                          "s", str(path.resolve()))[0]
        status = next((s for s in map(lambda line: finished(line, transfer), monitor.stdout) if s), None)
    finally:
        timer.cancel()
        monitor.kill()
        try:
            busctl("call", "org.bluez.obex", "/org/bluez/obex", "org.bluez.obex.Client1", "RemoveSession", "o", session)
        except SendError:
            pass
    if status is None:
        raise SendError("no answer", f"nothing back from the laptop in {TIMEOUT} s. accept the file on the laptop")
    if status == "error":
        raise SendError("laptop said no", "accept the file on the laptop, or turn on bluetooth sharing")


def main():
    args = sys.argv[1:]
    try:
        if args and ":" in args[0]:
            if not ADDRESS.match(args[0].upper()):
                raise SendError("bad address", f"{args[0]} is not a bluetooth address like 10:9F:41:B0:5B:E2")
            LAPTOP.parent.mkdir(exist_ok=True)
            LAPTOP.write_text(args.pop(0).upper() + "\n")
        to = LAPTOP.read_text().strip() if LAPTOP.exists() else ""
        if not to:
            raise SendError("no laptop set", "pair it, then run: uv run python -m outputs.send <its bluetooth address>")
        try:
            html = report.write(args[0] if args else None)[0]
        except LookupError:
            raise SendError("no report yet", "confirm some records on the device first") from None
        start = time.monotonic()
        push(html, to)
        print(f"sent {html.name} to {to} in {time.monotonic() - start:.1f} s")
    except SendError as e:
        print(f"{e.args[0]}: {e.args[1]}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
