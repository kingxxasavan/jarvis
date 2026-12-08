#!/usr/bin/env bash
# Install (or update) the Jarvis core on an Ubuntu VPS:
#   git clone https://github.com/kingxxasavan/jarvis.git && cd jarvis && sudo bash server/install.sh
# No website and no domain: the PC and the Lenovo reach Jarvis through SSH, and their installer sets
# that up. This only asks your Ollama and NVIDIA keys. To update: git pull, then run it again
# (secrets.toml, data/ and the memory pack are kept).
set -euo pipefail

APP=/opt/jarvis
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
JARVIS_HOME=/var/lib/jarvis
# shellcheck source=server/lib.sh
source "$SRC/server/lib.sh"

say() { printf '\n== %s\n' "$*"; }
die() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

wait_for_core() {
  for _ in $(seq 1 90); do
    if curl -fsS http://127.0.0.1:8765/health >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  journalctl -u jarvis-core -n 30 --no-pager || true
  die "the core didn't start. The log is above; also try: journalctl -u jarvis-core -f"
}

[ "$(id -u)" -eq 0 ] || die "run it with sudo: sudo bash server/install.sh"
[ -f "$SRC/core/pyproject.toml" ] || die "run this script from inside the jarvis repo"
command -v apt-get >/dev/null || die "this script is for Ubuntu or Debian"

say "Checking the machine"
total_mb=$(free -m | awk '/^Mem:/{print $2}')
echo "RAM: ${total_mb} MB, CPU cores: $(nproc), free disk: $(df -h / | awk 'NR==2{print $4}')"
if [ "$total_mb" -lt 1500 ]; then
  echo "WARNING: less than 1500 MB of RAM. The core needs about 400 MB, so it should fit,"
  echo "         but keep other programs on this server light."
fi

say "Installing system packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q ca-certificates curl git rsync openssh-server
if [ ! -x /usr/local/bin/uv ]; then
  curl -LsSf https://astral.sh/uv/install.sh \
    | env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 INSTALLER_NO_MODIFY_PATH=1 sh
fi
UV=/usr/local/bin/uv

say "Creating the jarvis user and $APP"
if ! id jarvis >/dev/null 2>&1; then
  useradd --system --home-dir "$JARVIS_HOME" --create-home --shell /usr/sbin/nologin jarvis
fi
if [ "$SRC" != "$APP" ]; then
  sync_code "$SRC" "$APP"
fi
rm -f "$APP/data/setup-token"  # left by the old website setup, which is gone

say "Memory pack (what Jarvis knows about you)"
case "$(pack_state "$SRC" "$APP")" in
  clone)
    copy_pack "$SRC" "$APP"
    echo "Copied it from $SRC/$PACK_DIR."
    ;;
  server)
    echo "Keeping the one already on the server."
    ;;
  missing)
    echo "Not here yet, skipped. The PC installer sends it if it finds jarvis-memory-pack.zip in your"
    echo "Downloads folder. Until then Jarvis starts without it."
    ;;
esac
chown -R jarvis:jarvis "$APP"
chmod 750 "$APP"

say "Installing Python 3.12 and the core (about a minute)"
cd "$APP"
runuser -u jarvis -- env HOME="$JARVIS_HOME" \
  UV_PYTHON_INSTALL_DIR="$APP/.uv-python" UV_CACHE_DIR="$APP/.uv-cache" \
  "$UV" sync --package jarvis-core --no-dev --frozen

say "Starting the jarvis-core service (only reachable from this server: the PC comes in over SSH)"
install -m 644 "$APP/server/jarvis-core.service" /etc/systemd/system/jarvis-core.service
systemctl daemon-reload
systemctl enable -q jarvis-core
systemctl restart jarvis-core
systemctl enable -q --now ssh 2>/dev/null || true
wait_for_core
pid=$(systemctl show -p MainPID --value jarvis-core 2>/dev/null || true)
if [ -n "$pid" ] && [ "$pid" != 0 ]; then
  echo "Core memory: $(( $(ps -o rss= -p "$pid") / 1024 )) MB (should stay under 400)"
fi

say "AI keys"
if [ -t 0 ]; then
  before=$(sha256sum "$APP/secrets.toml" 2>/dev/null || true)
  # Run as root so the hidden prompts always reach this terminal; the file goes back to jarvis.
  if ! PYTHONDONTWRITEBYTECODE=1 "$APP/.venv/bin/python" -m jarvis_core.setup_cli \
      --secrets "$APP/secrets.toml" --settings "$APP/settings.toml"; then
    die "setup didn't finish. Run the same command again to pick it up."
  fi
  if [ -f "$APP/secrets.toml" ]; then
    chown jarvis:jarvis "$APP/secrets.toml"
    chmod 600 "$APP/secrets.toml"
  fi
  if [ "$(sha256sum "$APP/secrets.toml" 2>/dev/null || true)" != "$before" ]; then
    echo "Restarting Jarvis with the new keys..."
    systemctl restart jarvis-core
    wait_for_core
  fi
else
  echo "No terminal here, so the AI keys weren't asked. Run this again in an SSH window to add them."
fi

say "Done"
echo "Check him:  curl -s localhost:8765/health      Logs:  journalctl -u jarvis-core -f"
echo "Next, on the main PC, in its copy of the repo:"
echo "  powershell -ExecutionPolicy Bypass -File deploy\\install-pc.ps1"
echo "It asks for this server's address (the one you SSH to, e.g. $(hostname -I | awk '{print $1}'))"
echo "and your root password once. Then the Lenovo: same, with -Role lenovo."
