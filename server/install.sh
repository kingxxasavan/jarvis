#!/usr/bin/env bash
# Install (or update) the Jarvis core on an Ubuntu VPS and set it up, all in the terminal:
#   git clone https://github.com/kingxxasavan/jarvis.git && cd jarvis
#   sudo bash server/install.sh                      (asks for your domain)
#   sudo bash server/install.sh jarvis.example.com
# To update later: git pull, then run it again. secrets.toml, data/ and the memory pack are kept.
set -euo pipefail

APP=/opt/jarvis
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
JARVIS_HOME=/var/lib/jarvis
CADDY_SITE=/etc/caddy/jarvis.caddy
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

DOMAIN="${1:-}"
if [ -z "$DOMAIN" ]; then
  saved="$(saved_domain "$CADDY_SITE")"
  if [ -t 0 ]; then
    read -r -p "Your Jarvis domain (like jarvis.example.com)${saved:+ [$saved]}: " DOMAIN
  fi
  DOMAIN="${DOMAIN:-$saved}"
fi
[ -n "$DOMAIN" ] || die "give your domain: sudo bash server/install.sh jarvis.example.com"
valid_domain "$DOMAIN" || die "that doesn't look like a domain: $DOMAIN"
WHO="${SUDO_USER:-$(id -un)}"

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
apt-get install -y -q ca-certificates curl gnupg git rsync debian-keyring debian-archive-keyring apt-transport-https
if ss -ltnp 2>/dev/null | grep -E ':(80|443)[[:space:]]' | grep -vq caddy; then
  ss -ltnp | grep -E ':(80|443)[[:space:]]' || true
  die "another web server (nginx or apache?) is using port 80 or 443. Stop it first, then run this again."
fi
if ! command -v caddy >/dev/null; then
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/gpg.key \
    | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt \
    > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -q
  apt-get install -y -q caddy
fi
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
    echo "It isn't in git (it's private), so copy it over from your PC. On the PC, open PowerShell in"
    echo "the folder that has the memory-pack folder in it and run:"
    echo "  $(scp_hint "$SRC" "$WHO" "$DOMAIN")"
    echo "(If the domain doesn't work yet, use the server's IP instead: $(hostname -I | awk '{print $1}'))"
    if [ -t 0 ]; then
      while :; do
        read -r -p "Press Enter when it's copied, or type skip: " answer
        if [ "$answer" = skip ]; then
          echo "Skipped. Jarvis starts without it; copy it later and run this again."
          break
        fi
        if [ "$(pack_state "$SRC" "$APP")" = clone ]; then
          copy_pack "$SRC" "$APP"
          echo "Got it."
          break
        fi
        echo "Not there yet: $SRC/$PACK_DIR/pack.json"
      done
    else
      echo "Jarvis starts without it; copy it later and run this again."
    fi
    ;;
esac
chown -R jarvis:jarvis "$APP"
chmod 750 "$APP"

say "Installing Python 3.12 and the core (about a minute)"
cd "$APP"
runuser -u jarvis -- env HOME="$JARVIS_HOME" \
  UV_PYTHON_INSTALL_DIR="$APP/.uv-python" UV_CACHE_DIR="$APP/.uv-cache" \
  "$UV" sync --package jarvis-core --no-dev --frozen

say "Starting the jarvis-core service"
install -m 644 "$APP/server/jarvis-core.service" /etc/systemd/system/jarvis-core.service
systemctl daemon-reload
systemctl enable -q jarvis-core
systemctl restart jarvis-core

say "Setting up HTTPS for $DOMAIN"
sed "s/JARVIS_DOMAIN/$DOMAIN/" "$APP/server/Caddyfile" > "$CADDY_SITE"
CF=/etc/caddy/Caddyfile
if ! grep -qs "import $CADDY_SITE" "$CF"; then
  if [ -f "$CF" ]; then
    cp "$CF" "$CF.bak-$(date +%Y%m%d%H%M%S)"
  fi
  if [ -f "$CF" ] && ! grep -q 'The Caddyfile is an easy way' "$CF" && grep -qv '^[[:space:]]*\(#.*\)\?$' "$CF"; then
    printf '\nimport %s\n' "$CADDY_SITE" >> "$CF"  # keeps your other sites
  else
    printf 'import %s\n' "$CADDY_SITE" > "$CF"  # replaces the stock example
  fi
fi
caddy validate --config "$CF" --adapter caddyfile >/dev/null
systemctl enable -q caddy
systemctl reload caddy 2>/dev/null || systemctl restart caddy
if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  ufw allow 80/tcp >/dev/null
  ufw allow 443/tcp >/dev/null
  echo "Opened ports 80 and 443 in ufw."
fi

say "Checking DNS"
ips=$(hostname -I 2>/dev/null || true)
resolved=$(getent ahostsv4 "$DOMAIN" | awk '{print $1; exit}' || true)
if [ -z "$resolved" ]; then
  echo "$DOMAIN doesn't resolve yet. At your domain registrar, add an A record:"
  echo "  name: ${DOMAIN%%.*} (or the full $DOMAIN)   value: this server's public IP ($ips)"
  echo "Caddy gets the HTTPS certificate by itself once it resolves (can take a few minutes)."
elif ! grep -qw -- "$resolved" <<<"$ips"; then
  echo "$DOMAIN points to $resolved, which isn't one of this server's addresses ($ips)."
  echo "If your VPS provider uses NAT that's fine; otherwise fix the A record."
else
  echo "$DOMAIN points here ($resolved). Good."
fi

say "Waiting for Jarvis to come up"
wait_for_core
pid=$(systemctl show -p MainPID --value jarvis-core 2>/dev/null || true)
if [ -n "$pid" ] && [ "$pid" != 0 ]; then
  echo "Core memory: $(( $(ps -o rss= -p "$pid") / 1024 )) MB (should stay under 400)"
fi

say "Setup"
if [ -t 0 ]; then
  before=$(sha256sum "$APP/secrets.toml" 2>/dev/null || true)
  # Run as root so the hidden prompts always reach this terminal; the file goes back to jarvis.
  if ! PYTHONDONTWRITEBYTECODE=1 "$APP/.venv/bin/python" -m jarvis_core.setup_cli \
      --secrets "$APP/secrets.toml" --settings "$APP/settings.toml" \
      --setup-token "$APP/data/setup-token"; then
    die "setup didn't finish. Run the same command again to pick it up."
  fi
  if [ -f "$APP/secrets.toml" ]; then
    chown jarvis:jarvis "$APP/secrets.toml"
    chmod 600 "$APP/secrets.toml"
  fi
  if [ "$(sha256sum "$APP/secrets.toml" 2>/dev/null || true)" != "$before" ]; then
    echo "Restarting Jarvis with the new settings..."
    systemctl restart jarvis-core
    wait_for_core
  fi
else
  echo "No terminal here, so finish the setup by hand:"
  if [ -f "$APP/data/setup-token" ]; then
    echo "  Open https://$DOMAIN/setup   setup token: $(cat "$APP/data/setup-token")"
  fi
  echo "  If you don't have device keys yet (making one replaces that machine's old key):"
  echo "    sudo bash $APP/server/pair.sh pc pc   and   sudo bash $APP/server/pair.sh lenovo lenovo"
fi

say "Done"
echo "Status page: https://$DOMAIN/status (password + a code from the app)"
echo "Logs:        journalctl -u jarvis-core -f"
echo "Next, on the main PC, in its copy of the repo:"
echo "  powershell -ExecutionPolicy Bypass -File deploy\\install-pc.ps1"
echo "  (it asks for the domain $DOMAIN and the pc device key)"
echo "Then the Lenovo: same, with -Role lenovo -ModelsFrom <copy of the PC's agent\\models>."
