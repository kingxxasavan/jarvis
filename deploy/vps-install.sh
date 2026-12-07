#!/usr/bin/env bash
# Install (or update) the Jarvis core on an Ubuntu VPS. Run it from your clone of the repo:
#   sudo bash deploy/vps-install.sh jarvis.example.com
# To update later: git pull, then run the same command again. secrets.toml and data/ are kept.
set -euo pipefail

DOMAIN="${1:-}"
APP=/opt/jarvis
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
JARVIS_HOME=/var/lib/jarvis

say() { printf '\n== %s\n' "$*"; }
die() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "run it with sudo: sudo bash deploy/vps-install.sh <your domain>"
[ -n "$DOMAIN" ] || die "give your domain: sudo bash deploy/vps-install.sh jarvis.example.com"
[[ "$DOMAIN" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]] || die "that doesn't look like a domain: $DOMAIN"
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
mkdir -p "$APP"
if [ "$SRC" != "$APP" ]; then
  rsync -a --delete \
    --exclude '.git/' --exclude '.venv/' --exclude '.uv-python/' --exclude '.uv-cache/' \
    --exclude 'secrets.toml' --exclude 'secrets.toml.*' --exclude 'data/' --exclude 'logs/' \
    --exclude 'agent/models/' --exclude 'agent.toml' --exclude 'agent.secrets.toml' \
    --exclude '.superpowers/' \
    "$SRC/" "$APP/"
fi
chown -R jarvis:jarvis "$APP"
chmod 750 "$APP"

say "Installing Python 3.12 and the core (about a minute)"
cd "$APP"
runuser -u jarvis -- env HOME="$JARVIS_HOME" \
  UV_PYTHON_INSTALL_DIR="$APP/.uv-python" UV_CACHE_DIR="$APP/.uv-cache" \
  "$UV" sync --package jarvis-core --no-dev --frozen

say "Starting the jarvis-core service"
install -m 644 "$APP/deploy/jarvis-core.service" /etc/systemd/system/jarvis-core.service
systemctl daemon-reload
systemctl enable -q jarvis-core
systemctl restart jarvis-core

say "Setting up HTTPS for $DOMAIN"
sed "s/JARVIS_DOMAIN/$DOMAIN/" "$APP/deploy/Caddyfile" > /etc/caddy/jarvis.caddy
CF=/etc/caddy/Caddyfile
if ! grep -qs 'import /etc/caddy/jarvis.caddy' "$CF"; then
  if [ -f "$CF" ]; then
    cp "$CF" "$CF.bak-$(date +%Y%m%d%H%M%S)"
  fi
  if [ -f "$CF" ] && ! grep -q 'The Caddyfile is an easy way' "$CF" && grep -qv '^[[:space:]]*\(#.*\)\?$' "$CF"; then
    printf '\nimport /etc/caddy/jarvis.caddy\n' >> "$CF"  # keeps your other sites
  else
    printf 'import /etc/caddy/jarvis.caddy\n' > "$CF"  # replaces the stock example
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
up=no
for _ in $(seq 1 90); do
  if curl -fsS http://127.0.0.1:8765/health >/dev/null 2>&1; then up=yes; break; fi
  sleep 1
done
if [ "$up" != yes ]; then
  journalctl -u jarvis-core -n 30 --no-pager || true
  die "the core didn't start. The log is above; also try: journalctl -u jarvis-core -f"
fi
pid=$(systemctl show -p MainPID --value jarvis-core 2>/dev/null || true)
if [ -n "$pid" ] && [ "$pid" != 0 ]; then
  echo "Core memory: $(( $(ps -o rss= -p "$pid") / 1024 )) MB (should stay under 400)"
fi

say "Done"
if [ -f "$APP/data/setup-token" ]; then
  echo "1. Open https://$DOMAIN/setup"
  echo "   Setup token: $(cat "$APP/data/setup-token")"
  echo "   Set your password, scan the QR code with your authenticator app, and paste your"
  echo "   Ollama and NVIDIA keys. Jarvis restarts by himself after that."
else
  echo "1. Already set up. Log in at https://$DOMAIN/login"
fi
echo "2. Make a key for each machine (each key is shown once):"
echo "     sudo bash $APP/deploy/pair.sh pc pc"
echo "     sudo bash $APP/deploy/pair.sh lenovo lenovo"
echo "3. On the PC, in the repo folder: powershell -ExecutionPolicy Bypass -File deploy\\install-pc.ps1"
echo "Logs: journalctl -u jarvis-core -f      Status page: https://$DOMAIN/status"
