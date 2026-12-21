#!/usr/bin/env bash
# Runs tests/gui_check.py on a hidden screen with a private home folder.
# Safe while a screen reader is running: no real DISPLAY, no accessibility bus, no speech.
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d /tmp/owc-gui.XXXX)
chmod 700 "$work"
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/home" "$work/run" "$work/bin"
printf '#!/bin/sh\necho "$*" >> %s/spoken.log\n' "$work" > "$work/bin/spd-say"
chmod +x "$work/bin/spd-say"
cd "$here"
env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS -u AT_SPI_BUS_ADDRESS \
  HOME="$work/home" XDG_DATA_HOME="$work/home/data" XDG_CONFIG_HOME="$work/home/config" XDG_CACHE_HOME="$work/home/cache" \
  XDG_RUNTIME_DIR="$work/run" NO_AT_BRIDGE=1 OPEN_WORLD_CENTRAL_LISTEN=127.0.0.1 SPOKEN="$work/spoken.log" \
  nix-shell --run "PATH=$work/bin:\$PATH dbus-run-session -- xvfb-run -a python3 tests/gui_check.py"
