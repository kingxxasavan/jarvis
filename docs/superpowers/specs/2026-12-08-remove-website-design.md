# Remove the website (short design)

Approved by Savan, 8 Dec: "take it all out i can acess my ssh server through shelelngng either way".

## Why

Since the SSH link (7 Dec) the website is switched off (`[server] web = false`), but its code and
libraries are still installed. He reaches the server through SSH (and Shellngn from anywhere), so the
login, setup and status pages will not come back. Less code, fewer libraries, a smaller install.

## Goals

- Delete the web login: `core/jarvis_core/web.py`, `core/jarvis_core/templates/` (login, setup, status),
  passwords, 2-step codes, QR, sessions, login lockout, the setup token, the `web` switch.
- The terminal setup only asks the AI keys (the web-off path becomes the only path).
- Drop the libraries only the website used: argon2-cffi, jinja2, pyotp, python-multipart, segno.
- Drop `web_password_hash` and `totp_seed` from `Secrets` and `secrets.example.toml`.
- The core no longer trusts proxy headers (there is no Caddy); fix the stale Caddy comment.
- The server installer stops passing `--setup-token` and deletes a leftover `data/setup-token`.
- Docs say the website is gone, not "switched off".

## Non-goals

- No change to the SSH link, the agent, memory, brain or the device protocol.
- The old design docs, plans and build log stay as history.

## Anti-goals

- An old `secrets.toml` or `settings.toml` that still has `web_password_hash`, `totp_seed` or `web`
  must still load (pydantic ignores unknown keys; a test pins it), or his server stops on the next pull.
- `/health` keeps giving the full data only to the server itself (127.0.0.1 / ::1) and `{"ok": true}` to
  anyone else, judged by the real peer address only.

## Approaches

1. **Take it all out** (picked by Savan): delete the code, libraries, tests and switch.
2. Keep it switched off: nothing to do, but 600+ lines and 5 libraries stay for nothing.
3. Move it to an optional extra: still code to keep working with no one using it.

## Builder's calls

- The secrets.toml writer (`update_secrets_file`, used by setup and pair) moves out of `auth.py` into
  `core/jarvis_core/secrets_file.py`; `auth.py` is deleted. Its tests move to `tests/core/test_secrets_file.py`.
- `create_app` loses `setup_token_path`, `secrets_path`, `restart` and `clock`; the core's `__main__`
  loses `restart`.
- The HTML security headers middleware goes (no HTML is served).
