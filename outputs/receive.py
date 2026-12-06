"""
- the laptop side of the sync, for linux: receives the device's report over bluetooth and opens it in the browser
- runs obexd (bluez's file receiver) in auto-accept mode into ~/Downloads/takt/, and opens each takt-*.html
  once it has finished arriving. a report sent again opens again
- mac and windows don't need this: their own bluetooth settings can receive files (and a mac opens them)
- needs bluez-obexd (fedora: sudo dnf install bluez-obexd) and the laptop paired with the device
- standard library only, so it runs without installing the rest of the repo
- auto-accept takes files from any paired device: run it for the demo, stop it with ctrl+c afterwards
- run on the laptop from the repo root: uv run --no-project python outputs/receive.py [folder]
  (plain python3 works too: no packages needed)
"""

import platform
import subprocess
import sys
import time
from pathlib import Path

OBEXD = [Path("/usr/libexec/bluetooth/obexd"), Path("/usr/lib/bluetooth/obexd")]  # fedora and debian, then arch
SETTLE_S = 1.0  # a file that changed more recently than this may still be arriving


def find_obexd() -> Path:
    for path in OBEXD:
        if path.exists():
            return path
    sys.exit("obexd isn't installed. on fedora run: sudo dnf install bluez-obexd (ubuntu: sudo apt install bluez-obexd)")


# reports that are new or sent again since last time, and have finished arriving. remembers them in seen
def new_reports(folder: Path, seen: dict, now: float) -> list[Path]:
    ready = []
    for path in sorted(folder.glob("takt-*.html")):
        try:
            changed = path.stat().st_mtime
        except FileNotFoundError:
            continue
        if seen.get(path) != changed and now - changed >= SETTLE_S:
            seen[path] = changed
            ready.append(path)
    return ready


def open_in_browser(path: Path) -> None:
    opener = "open" if platform.system() == "Darwin" else "xdg-open"
    subprocess.Popen([opener, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"opened {path.name}", flush=True)


def main():
    folder = Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else Path.home() / "Downloads" / "takt"
    folder.mkdir(parents=True, exist_ok=True)
    obexd = find_obexd()
    # gnome runs its own receiver, which holds the name obexd needs. it comes back by itself when something needs it
    subprocess.run(["systemctl", "--user", "stop", "obex.service"], capture_output=True)
    proc = subprocess.Popen([str(obexd), "--auto-accept", f"--root={folder}", "--nodetach"])
    time.sleep(1)
    if proc.poll() is not None:
        sys.exit("obexd stopped right away: another receiver is probably running. "
                 "stop it with: systemctl --user stop obex, then run this again")
    seen = {path: path.stat().st_mtime for path in folder.glob("takt-*.html")}  # reports already there stay shut
    print(f"waiting for reports in {folder}. hold both buttons on the device to send one. ctrl+c to stop", flush=True)
    try:
        while proc.poll() is None:
            for path in new_reports(folder, seen, time.time()):
                open_in_browser(path)
            time.sleep(0.5)
        print("obexd stopped. is bluetooth on? run this again to restart it")
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()
