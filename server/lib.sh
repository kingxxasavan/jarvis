# shellcheck shell=bash
# The parts of server/install.sh worth testing on their own (tests/deploy/test_server_scripts.py).

PACK_DIR=memory/memory-pack  # what Jarvis knows about Savan: not in git, copied over from his PC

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

# ---- SSH link: each machine gets a key that can only open the tunnel to the core ----

# shellcheck disable=SC2034  # used by add-device.sh, which sources this file
TUNNEL_USER=jarvistunnel
CORE_PORT=8765

# One ed25519 public key and an optional one-word comment, nothing else (no options in front).
# Prints it as "ssh-ed25519 <key>".
clean_pubkey() {
  local line="${1//$'\r'/}"
  line="$(printf '%s' "$line" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"
  [[ "$line" =~ ^ssh-ed25519\ ([A-Za-z0-9+/]+={0,3})(\ [A-Za-z0-9@._-]+)?$ ]] || return 1
  printf 'ssh-ed25519 %s\n' "${BASH_REMATCH[1]}"
}

# The authorized_keys line for one machine: forwarding to the core's port and nothing else.
# permitlisten names port 1, which this user can't bind, so -R gets nothing ("none" breaks the line).
tunnel_line() {
  printf 'restrict,port-forwarding,permitlisten="127.0.0.1:1",permitopen="127.0.0.1:%s" %s jarvis-%s\n' "$CORE_PORT" "$2" "$1"
}

# Put LINE in the authorized_keys FILE in place of that role's old line; other lines stay.
put_key() {
  local file="$1" role="$2" line="$3" tmp
  mkdir -p "$(dirname "$file")"
  tmp="$(mktemp "$file.XXXXXX")"
  if [ -f "$file" ]; then
    grep -v " jarvis-$role\$" "$file" > "$tmp" || true
  fi
  printf '%s\n' "$line" >> "$tmp"
  chmod 600 "$tmp"
  mv "$tmp" "$file"
}

# Read a base64 tar.gz of memory-pack/ on stdin and put it in APP/memory/memory-pack.
# Anything that isn't plain files under memory-pack/ with a pack.json is refused, and then nothing changes.
unpack_pack() {
  local app="$1" tmp
  tmp="$(mktemp -d)"
  if ! tr -d '\r\n ' | base64 -d > "$tmp/pack.tgz" 2>/dev/null \
      || ! tar -tvzf "$tmp/pack.tgz" > "$tmp/types" 2>/dev/null \
      || ! tar -tzf "$tmp/pack.tgz" > "$tmp/names" 2>/dev/null \
      || grep -qv '^[-d]' "$tmp/types" \
      || grep -qvE '^memory-pack(/[A-Za-z0-9._ -]+)*/?$' "$tmp/names" \
      || grep -qE '(^|/)\.\.(/|$)' "$tmp/names"; then
    rm -rf "$tmp"
    return 1
  fi
  mkdir "$tmp/out"
  tar -xzf "$tmp/pack.tgz" -C "$tmp/out" --no-same-owner --no-same-permissions --warning=no-unknown-keyword
  if [ ! -f "$tmp/out/memory-pack/pack.json" ]; then
    rm -rf "$tmp"
    return 1
  fi
  mkdir -p "$app/memory"
  rm -rf "${app:?}/$PACK_DIR"
  mv "$tmp/out/memory-pack" "$app/$PACK_DIR"
  rm -rf "$tmp"
}
