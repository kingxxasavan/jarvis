# Server installer: install and set up in one go (design, approved 2026-12-07)

## Why

Savan wants to set up the VPS with one command and never leave the terminal. Today it is three steps:
`deploy/vps-install.sh`, then the `/setup` web page (token, password, QR, AI keys), then `pair.sh` twice.
The server has no browser and should not hold his GitHub login, so it clones the public repo. That means
the personal memory files can't stay in git.

## Goals

1. `git clone https://github.com/kingxxasavan/jarvis.git && cd jarvis && sudo bash server/install.sh`
   installs everything and walks through the whole setup in the terminal:
   domain, memory pack, password, two-step code (QR shown in the terminal), Ollama and NVIDIA keys
   (checked live), and the pc and lenovo device keys (shown once).
2. Running it again later updates the code and keeps secrets.toml, data/ and the memory pack.
3. The repo stays public with no personal memory in the current tree.

## Non-goals

- Rewriting git history to wipe the old memory files. Separate step, only with Savan's explicit OK.
- Moving the Python code (core/, shared/), changing the PC installer, removing the web `/setup` page
  (it stays as the fallback).

## Anti-goals (a failure even if it works)

- A secret in an env var, a command line argument, a log, the screen or git. Exceptions on purpose: the
  QR code and its seed (that is how the phone gets it) and the device keys, each shown once.
- An update that deletes the memory pack, secrets.toml or data/ on the server.

## Approaches (Savan picked 1)

1. **A `server/` folder for everything you run on the server** (picked): the new `server/install.sh`,
   `pair.sh`, the Caddyfile and the systemd unit. Python code stays put because `shared/` is used by both
   machines. Small change.
2. Move core/ into server/ too: cleaner to read, but touches the workspace, every test path and the docs,
   and shared/ still lives outside. More churn for the same result.
3. Sparse checkout of only the server folder: overkill for a 120-file repo.

## Design

**Layout.** `git mv` deploy/vps-install.sh to server/install.sh, and pair.sh, Caddyfile and
jarvis-core.service to server/. deploy/ keeps install-pc.ps1. Bash pieces worth testing live in
server/lib.sh, which install.sh sources.

**Memory out of git.** memory/memory-pack/ and memory/savan-memory.md are untracked and git-ignored
(build_pack.py stays). Savan gets the pack as a zip in the chat first, because a fresh clone won't have it.
The installer looks for the pack in the clone, then in /opt/jarvis. If neither has it, it prints the
`scp` command to run from his PC and waits for Enter (or `skip`). The code sync never deletes the pack in
/opt/jarvis.

**Core.** A missing pack is a calm warning ("I don't have your memory pack yet, sir.") instead of a
spoken error with a file path. Running the installer again after copying it imports it.

**Terminal setup** (`python -m jarvis_core.setup_cli`, run by install.sh as root on a real terminal;
install.sh gives secrets.toml back to the jarvis user, mode 600):
1. Already set up (a password hash exists): say so and skip to device keys.
2. Password, hidden, twice, at least 12 characters.
3. A new TOTP seed: QR printed in the terminal plus the seed as text; type a 6-digit code (one step of
   clock drift allowed) until it's right.
4. Ollama key, then NVIDIA key, hidden. Each is checked with a one-token chat call to the provider's first
   model in settings.toml. 401/403: "that key was refused", type it again or leave blank to skip. Any other
   failure: "couldn't check it, keeping it".
5. Write everything with the existing `update_secrets_file`, delete the setup token.
6. Device keys for pc and lenovo, only the ones that don't exist yet, shown once.
Then install.sh restarts the core and checks /health.

**Domain.** First argument, else asked; on a re-run the default comes from /etc/caddy/jarvis.caddy.

**No terminal** (piped or automated): the setup step is skipped and the old instructions are printed
(web `/setup`, `server/pair.sh`).

## Calls made by the builder (Savan can overrule)

- Setup runs as root, not as the jarvis user, so the hidden prompts always reach the terminal; the
  secrets file is chowned to jarvis afterwards.
- The key check spends one token of the free quota per key.
- Re-running never makes new device keys; `server/pair.sh` does that.
