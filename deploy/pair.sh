#!/usr/bin/env bash
# Make a device key for one machine, then restart the core so it accepts it.
#   sudo bash /opt/jarvis/deploy/pair.sh pc pc            the main PC
#   sudo bash /opt/jarvis/deploy/pair.sh lenovo lenovo    the Lenovo
# The key is shown once. Paste it into install-pc.ps1 on that machine.
set -euo pipefail
APP=/opt/jarvis
DEVICE="${1:-}"
ROLE="${2:-}"

if [ "$(id -u)" -ne 0 ]; then
  echo "Run it with sudo: sudo bash $APP/deploy/pair.sh <device_id> <pc|lenovo>" >&2
  exit 1
fi
if ! [[ "$DEVICE" =~ ^[a-z0-9_-]+$ ]] || { [ "$ROLE" != pc ] && [ "$ROLE" != lenovo ]; }; then
  echo "Usage: sudo bash $APP/deploy/pair.sh <device_id> <pc|lenovo>   e.g. pair.sh pc pc" >&2
  exit 1
fi
if [ ! -x "$APP/.venv/bin/python" ]; then
  echo "Jarvis isn't installed in $APP yet. Run deploy/vps-install.sh first." >&2
  exit 1
fi

cd "$APP"
runuser -u jarvis -- "$APP/.venv/bin/python" -m jarvis_core.pair "$DEVICE" "$ROLE" --secrets "$APP/secrets.toml"
systemctl restart jarvis-core
echo "Core restarted with the new key."
