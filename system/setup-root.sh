#!/usr/bin/env bash
# - the one-time steps on the pi that need root. needs internet once, for the package
# - bluez-obexd: lets outputs/send.py push the report to the laptop over bluetooth
# - linger: the takt services start on boot without anyone logging in (see system/install.sh)
# - run on the pi from the repo root: sudo bash system/setup-root.sh
set -euo pipefail

if [ "$(id -u)" != "0" ]; then
  echo "this needs root. run: sudo bash system/setup-root.sh"
  exit 1
fi
user="${SUDO_USER:-}"
if [ -z "$user" ] || [ "$user" = "root" ]; then
  echo "run it with sudo from the normal pi user, not as root, so linger is set for the right user"
  exit 1
fi

if ! apt-get update -qq; then
  echo "couldn't reach the package servers. connect the pi to the internet (wifi or a phone hotspot), then run this again"
  exit 1
fi
apt-get install -y bluez-obexd
loginctl enable-linger "$user"
echo "done: bluez-obexd installed, linger on for $user"
