# shellcheck shell=bash
# The parts of server/install.sh worth testing on their own (tests/deploy/test_server_scripts.py).

PACK_DIR=memory/memory-pack  # what Jarvis knows about Savan: not in git, copied over from his PC

# A real domain name: letters, digits, dots and dashes, at least one dot, no leading dash.
valid_domain() {
  [[ "${1:-}" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]] && [[ "$1" == *.* ]]
}

# The domain an earlier run put in /etc/caddy/jarvis.caddy (empty if none).
saved_domain() {
  [ -f "${1:-}" ] || return 0
  awk '!/^[[:space:]]*#/ && NF { print $1; exit }' "$1"
}

# Copy the code from the clone to /opt/jarvis. --delete only touches what came from git: secrets,
# data, logs, models and the memory pack are excluded, so an update never removes them.
sync_code() {
  local src="$1" app="$2"
  mkdir -p "$app"
  rsync -a --delete \
    --exclude '.git/' --exclude '.venv/' --exclude '.uv-python/' --exclude '.uv-cache/' \
    --exclude 'secrets.toml' --exclude 'secrets.toml.*' --exclude 'data/' --exclude 'logs/' \
    --exclude 'agent/models/' --exclude 'agent.toml' --exclude 'agent.secrets.toml' \
    --exclude '.superpowers/' --exclude "$PACK_DIR/" --exclude 'memory/savan-memory.md' \
    "$src/" "$app/"
}

# Where the memory pack is: "clone" (the repo folder you ran this from), "server" (already in
# /opt/jarvis) or "missing".
pack_state() {
  if [ -f "$1/$PACK_DIR/pack.json" ]; then
    echo clone
  elif [ -f "$2/$PACK_DIR/pack.json" ]; then
    echo server
  else
    echo missing
  fi
}

# Put the clone's memory pack in /opt/jarvis (nothing to do when running from /opt/jarvis itself).
copy_pack() {
  local src app
  src="$(cd "$1" && pwd -P)"
  app="$(mkdir -p "$2" && cd "$2" && pwd -P)"
  [ "$src" = "$app" ] && return 0
  mkdir -p "$app/memory"
  rsync -a --delete "$src/$PACK_DIR/" "$app/$PACK_DIR/"
}

# The command to run on the PC, in the folder that holds memory-pack.
scp_hint() {
  echo "scp -r memory-pack $2@$3:$1/memory/"
}
