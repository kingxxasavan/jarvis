#!/usr/bin/env bash
# Add the PC or the Lenovo. The PC installer runs this as root over SSH:
#   ssh root@SERVER bash /opt/jarvis/server/add-device.sh pc
# stdin: the machine's SSH public key on the first line, then (optional) the memory pack as a base64
# tar.gz of memory-pack/. It lets that key open the Jarvis tunnel and nothing else, takes the memory
# pack, makes the machine's device key and prints only that key (the installer saves it unseen).
set -euo pipefail

APP="${JARVIS_APP:-/opt/jarvis}"
TUNNEL_HOME="${JARVIS_TUNNEL_HOME:-/var/lib/jarvistunnel}"
ROLE="${1:-}"
# shellcheck source=server/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

note() { printf '%s\n' "$*" >&2; }  # stdout carries only the device key
die() { note "ERROR: $*"; exit 1; }

[ "$(id -u)" -eq 0 ] || die "run it as root (the PC installer logs in as root)"
[ "$ROLE" = pc ] || [ "$ROLE" = lenovo ] || die "usage: add-device.sh pc|lenovo"
[ -x "$APP/.venv/bin/python" ] || die "Jarvis isn't installed in $APP yet. Run server/install.sh first."

IFS= read -r first || true
key="$(clean_pubkey "$first")" || die "that isn't an ssh-ed25519 public key"
pack="$(cat)"

if ! id "$TUNNEL_USER" >/dev/null 2>&1; then
  useradd --system --home-dir "$TUNNEL_HOME" --create-home --shell /usr/sbin/nologin "$TUNNEL_USER"
fi
usermod -p '*' "$TUNNEL_USER"  # no password, but not "locked": sshd turns locked users away
put_key "$TUNNEL_HOME/.ssh/authorized_keys" "$ROLE" "$(tunnel_line "$ROLE" "$key")"
chmod 700 "$TUNNEL_HOME/.ssh"
chown -R "$TUNNEL_USER:$TUNNEL_USER" "$TUNNEL_HOME/.ssh"
note "The $ROLE can open the Jarvis tunnel now (that key can't do anything else)."

if [ -n "${pack//[[:space:]]/}" ]; then
  if unpack_pack "$APP" <<<"$pack"; then
    chown -R jarvis:jarvis "$APP/$PACK_DIR"
    note "Memory pack received."
  else
    note "WARNING: the memory pack didn't look right, so it was skipped."
  fi
fi

cd "$APP"
devkey="$(runuser -u jarvis -- "$APP/.venv/bin/python" -m jarvis_core.pair "$ROLE" "$ROLE" \
  --secrets "$APP/secrets.toml" --quiet)"
systemctl restart jarvis-core
note "Jarvis restarted with the $ROLE's device key."
sshd_conf="$(sshd -T 2>/dev/null || true)"
if grep -qiE '^allowtcpforwarding (no|remote)$' <<<"$sshd_conf"; then
  note "WARNING: this server's SSH has TCP forwarding switched off, so the tunnel can't open."
  note "         Set 'AllowTcpForwarding yes' in /etc/ssh/sshd_config, then: systemctl restart ssh"
fi
if grep -qiE '^allow(users|groups) ' <<<"$sshd_conf" \
    && ! grep -qiE "^allowusers (.* )?$TUNNEL_USER( |$)" <<<"$sshd_conf"; then
  note "WARNING: this server's SSH only lets some users in (AllowUsers/AllowGroups), so the tunnel"
  note "         can't log in. Add $TUNNEL_USER to AllowUsers in /etc/ssh/sshd_config, then: systemctl restart ssh"
fi
printf '%s\n' "$devkey"
