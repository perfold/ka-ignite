"""
- sends the day's laptop view (data/reports/<day>/takt-<day>.html, the pdf and the csv are inside it) to the laptop
  over bluetooth: obex object push, the same as "send file" on a phone. the report is written fresh first
- on the device: hold both buttons for 2 s (screen/show.py). by hand: uv run python -m outputs.send [laptop address] [day]
  the address is kept in data/laptop, so it's needed once
- setup, once:
  - pi: sudo apt install bluez-obexd
  - laptop, mac: system settings > general > sharing > bluetooth sharing on,
    "when receiving items: accept and open" (the report then opens by itself)
  - laptop, windows: settings > bluetooth > send or receive files via bluetooth > receive files
  - laptop, linux (fedora, ubuntu): keep a receiver running that saves to downloads (sudo dnf install bluez-obexd
    if it's missing, and systemctl --user stop obex first if it says the name is taken):
    /usr/libexec/bluetooth/obexd --auto-accept --root=$HOME/Downloads --nodetach
  - pair them: on the laptop open the bluetooth settings (so it can be found), on the pi run bluetoothctl:
    scan on, wait for the laptop's name, pair <address>, confirm the code on both, trust <address>, quit.
    mac address: system settings > bluetooth (option-click the menu bar icon) or system_profiler SPBluetoothDataType
- talks to obexd (bluez) on the user's d-bus with jeepney (pure python), over one connection for the whole push:
  obexd ends a session as soon as the connection that opened it closes
- on failure: one line "<short reason>: <how to fix>" on stderr, exit code 1. the screen shows the short reason
- run from the repo root
"""

import os
import re
import sys
import time

from jeepney import DBusAddress, HeaderFields, MatchRule, new_method_call
from jeepney.bus_messages import message_bus
from jeepney.wrappers import DBusErrorResponse, unwrap_msg

from outputs import report

LAPTOP = report.ROOT / "data" / "laptop"  # the laptop's bluetooth address, one line
TIMEOUT = 120  # seconds for the whole push, with time to click "accept" on the laptop
ADDRESS = re.compile(r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$")
# d-bus errors from obexd -> what the worker sees, and how to fix it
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
OBEX = DBusAddress("/org/bluez/obex", bus_name="org.bluez.obex", interface="org.bluez.obex.Client1")
# every change on obexd's objects: a transfer's end only shows as one of these, its object is gone right after
CHANGES = MatchRule(type="signal", interface="org.freedesktop.DBus.Properties", member="PropertiesChanged",
                    path_namespace="/org/bluez/obex")
RECEIVER = ("accept the file on the laptop, or start its receiver. linux: "
            "/usr/libexec/bluetooth/obexd --auto-accept --root=$HOME/Downloads --nodetach")


class SendError(Exception):
    pass


def why(stderr):
    text = stderr.strip().lower()
    for words, short, fix in WHY:
        if all(w in text for w in words):
            return short, fix
    return "not sent", stderr.strip().splitlines()[-1] if stderr.strip() else "unknown error"


# the user's d-bus, where obexd runs. started over ssh or from a service, its address can be missing from the env
def open_bus():
    from jeepney.io.blocking import open_dbus_connection

    try:
        return open_dbus_connection(os.environ.get("DBUS_SESSION_BUS_ADDRESS") or f"unix:path=/run/user/{os.getuid()}/bus")
    except OSError:
        raise SendError("no session bus", "run it as the pi user that is logged in, not with sudo") from None


# one d-bus method call, its answer's values. an error answer becomes a SendError the worker can read
def call(conn, address, method, signature, body):
    try:
        return unwrap_msg(conn.send_and_get_reply(new_method_call(address, method, signature, body), timeout=60))
    except DBusErrorResponse as e:
        raise SendError(*why(f"{e.name}: {' '.join(map(str, e.data))}")) from None
    except TimeoutError:
        raise SendError("laptop not found", "laptop on, bluetooth on, in range?") from None


# "complete" or "error" if this signal is the end of our transfer, else None
def finished(msg, transfer):
    if msg.header.fields.get(HeaderFields.path) != transfer:
        return None
    status = msg.body[1].get("Status", (None, None))[1]
    return status if status in ("complete", "error") else None


# one connection for the whole push: obexd ends a session the moment the connection that opened it goes away,
# which is why separate busctl calls never worked (the session was gone before the file was sent)
def push(path, to, connect=open_bus):
    with connect() as conn:
        unwrap_msg(conn.send_and_get_reply(message_bus.AddMatch(CHANGES), timeout=10))
        with conn.filter(CHANGES) as changes:  # listening before the transfer starts, so its end isn't missed
            session = call(conn, OBEX, "CreateSession", "sa{sv}", (to, {"Target": ("s", "opp")}))[0]
            sender = DBusAddress(session, bus_name="org.bluez.obex", interface="org.bluez.obex.ObjectPush1")
            status, end = None, time.monotonic() + TIMEOUT
            try:
                transfer = call(conn, sender, "SendFile", "s", (str(path.resolve()),))[0]
                while status is None:
                    status = finished(conn.recv_until_filtered(changes, timeout=max(0, end - time.monotonic())),
                                      transfer)
            except TimeoutError:
                raise SendError("no answer", f"nothing back from the laptop in {TIMEOUT} s. {RECEIVER}") from None
            finally:
                try:
                    call(conn, OBEX, "RemoveSession", "o", (session,))
                except SendError:
                    pass  # already gone: the laptop hung up
    if status == "error":
        raise SendError("laptop said no", RECEIVER)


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
