# SSH link instead of a public website (design, approved 2026-12-07)

Replaces the domain, HTTPS and web-login parts of `2026-12-07-server-installer-design.md`.
Changes the 6 Dec decision "Public website with strong login + 2-step code" (Savan, 7 Dec).

## Why

The VPS install kept stopping: a domain to find, other programs on ports 80/443, a password, a QR code,
a 2-step code, then an scp for the memory pack. Savan: "too many verification, all my devices will just
run through ssh, make it simpler". He already reaches the server over SSH.

## Goals

1. Server: `git clone` + `sudo bash server/install.sh` asks only the Ollama and NVIDIA keys (hidden).
   No domain, no Caddy, no ports 80/443, no password, no QR code. The memory pack is used if it is in the
   clone or already on the server; otherwise it is skipped without asking.
2. PC and Lenovo: `install-pc.ps1` asks the server address and headphones y/n. One SSH login (his server
   password, once) installs a Jarvis SSH key on the server, brings back the device key into
   agent.secrets.toml without showing it, and sends the memory pack along if the installer finds it.
3. The agent keeps its own SSH tunnel open and reopens it when it drops.
4. Brain, persona, memory, learning and the people profiles are unchanged.

## Non-goals

- Deleting the web login code: it stays in the core, switched off (`[server] web = false`), for the UI later.
- Rewriting git history, touching other programs on the VPS.

## Anti-goals

- A secret in an env var, a command line, a log, the screen or git. The device key travels inside the SSH
  session straight into agent.secrets.toml.
- A Jarvis SSH key that can do more than reach the Jarvis port: no shell, one forward only.
- The core reachable from the internet: it listens on 127.0.0.1:8765 only.

## Approaches

1. **SSH tunnel run by the agent** (picked): Windows has ssh built in; the server needs nothing open but
   SSH, which he already uses.
2. Public HTTPS with a domain (the old way): what kept failing; needs ports 80/443 and logins.
3. A VPN (Tailscale, WireGuard): an account or more setup; Tailscale was already turned down on 6 Dec.

## Design

**Core.** `ServerSettings.web: bool = True`; the repo's settings.toml sets `web = false`. With web off:
no /setup, /login, /status routes, no setup token, no spoken "I'm not set up yet". /health stays
(full data on loopback). Device keys on /ws/device stay required.

**Server setup (setup_cli).** With web off: ask only the AI keys that are missing (hidden, each checked);
no password, no QR, no device keys. With web on: as before.

**server/add-device.sh ROLE** (run as root over SSH by the PC installer). stdin: the PC's public key on the
first line, then optionally a base64 tar.gz of `memory-pack/`. It makes the system user `jarvistunnel`
(no shell), writes `restrict,port-forwarding,permitlisten="127.0.0.1:1",permitopen="127.0.0.1:8765" <key> jarvis-<role>` into its
authorized_keys (replacing that role's old line), unpacks the pack into /opt/jarvis/memory/ if sent, makes
the device key with `jarvis_core.pair --quiet`, restarts the core and prints only the device key on stdout.
It warns if sshd has TCP forwarding off.

**server/install.sh** drops domain, Caddy, ufw, DNS and the port check. It ends with the server address to
type on the PC. Caddyfile and pair.sh are removed.

**Agent.** `[tunnel]` in agent.toml (host, port 22, user `jarvistunnel`, key file, local port 18765,
remote port 8765). When present, the agent runs
`ssh -N -T -o BatchMode=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=3
-o StrictHostKeyChecking=accept-new -o IdentitiesOnly=yes -i KEY -p PORT -L 127.0.0.1:18765:127.0.0.1:8765
USER@HOST`, with no console window, logs its error lines, and restarts it after 1, 2, 5, 10, 30 s
(back to 1 s after a run of a minute). The link connects to `ws://127.0.0.1:18765/ws/device`.

**install-pc.ps1.** Asks the server address (IP, optionally `:port`) and the setup login (Enter = root).
Makes `agent.ssh_key` (ed25519, no passphrase, git-ignored, readable only by him) if missing, finds the memory
pack (`memory\memory-pack` in the repo, or `jarvis-memory-pack.zip` in Downloads), and runs one
`ssh root@server bash /opt/jarvis/server/add-device.sh ROLE` with the key and pack on stdin. The device
key it prints goes into agent.secrets.toml.

## Calls made by the builder

- The SSH key is its own file (`agent.ssh_key`), not inside agent.secrets.toml: ssh needs a file. Savan
  was told and said yes.
- Local port 18765 so it can't clash with anything on the PC using 8765.
- A non-root setup login needs passwordless sudo; root is the default because that is how he logs in.
