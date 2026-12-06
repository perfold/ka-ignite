#!/usr/bin/env bash
# - installs the takt services for this user: screen (with buttons and recording), worker, summaries
# - they start on boot without anyone logging in, as long as linger is on for this user (checked below)
# - no sudo needed. logs go to data/logs/<name>.log
# - run it again after copying new code over: it restarts the services, so they pick the new code up
# - run on the pi from the repo root: bash system/install.sh
set -euo pipefail
cd "$(dirname "$0")/.."

if [ "$(pwd)" != "$HOME/ka-ignite" ]; then
  echo "the services expect the repo at ~/ka-ignite, but it's at $(pwd). move it, or change the paths in system/*.service"
  exit 1
fi
if [ ! -x "$HOME/.local/bin/uv" ]; then
  echo "uv isn't at ~/.local/bin/uv. install it first: curl -LsSf https://astral.sh/uv/install.sh | sh"
  exit 1
fi
if [ "$(loginctl show-user "$USER" -p Linger --value)" != "yes" ]; then
  echo "warning: linger is off, so the services only start once someone logs in. fix: sudo loginctl enable-linger $USER"
fi

mkdir -p data/logs ~/.config/systemd/user
cp system/takt-*.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable takt-screen takt-worker takt-summarize
systemctl --user restart takt-screen takt-worker takt-summarize
systemctl --user --no-pager --lines=0 status takt-screen takt-worker takt-summarize | grep -E "●|Active:"
