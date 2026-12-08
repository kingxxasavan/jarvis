# Remove the Website Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Delete the switched-off web login (pages, passwords, 2-step, QR, sessions, setup token) and the libraries only it used.

**Architecture:** The core keeps /health and /ws/device only. The secrets.toml writer moves to its own module. The terminal setup's AI-keys path becomes the only path.

**Tech Stack:** Python 3.12, FastAPI, pydantic, uv workspace, bash.

**Spec:** docs/superpowers/specs/2026-12-08-remove-website-design.md

## Global Constraints

- An old `secrets.toml` / `settings.toml` with `web_password_hash`, `totp_seed` or `web` must still load.
- `/health`: full data only when the real peer is 127.0.0.1 or ::1, else `{"ok": true}`; no proxy headers trusted.
- Libraries removed from core: argon2-cffi, jinja2, pyotp, python-multipart, segno. `uv.lock` updated; `uv lock --check` passes.
- No change to the SSH link, agent, memory, brain or device protocol.
- Test first (RED, then GREEN) for every change.

## Review Focus

1. His server's secrets.toml from before (may hold `web_password_hash`/`totp_seed`): loads, keys kept. Test in Task 1.
2. settings.toml with `web = false` left over: loads. Test in Task 1.
3. A remote request with `X-Forwarded-For: 127.0.0.1`: still only `{"ok": true}`. Test in Task 1.
4. A leftover `/opt/jarvis/data/setup-token` from an earlier run: the installer deletes it. Test in Task 2.
5. `uv sync --frozen` on the server after the pull: the lock matches pyproject. Checked in Task 1.

---

### Task 1: Core without the website

**Files:**
- Create: `core/jarvis_core/secrets_file.py` (`update_secrets_file` moved from auth.py unchanged); `tests/core/test_secrets_file.py`
- Delete: `core/jarvis_core/web.py`, `core/jarvis_core/auth.py`, `core/jarvis_core/templates/`, `tests/core/test_auth.py`
- Modify: `core/jarvis_core/app.py`, `core/jarvis_core/setup_cli.py`, `core/jarvis_core/pair.py`, `core/jarvis_core/__main__.py`, `shared/jarvis_shared/config.py`, `settings.toml`, `secrets.example.toml`, `core/pyproject.toml`, `uv.lock`, `tests/core/test_app.py`, `tests/core/test_setup_cli.py`, `tests/shared/test_config.py`

**Interfaces:**
- Produces: `jarvis_core.secrets_file.update_secrets_file(path: Path, changes: dict) -> None`;
  `create_app(settings, secrets, *, brain=None, store=None, gateway=None, notices=None, hello_timeout_s=10.0)`;
  `run_setup(*, secrets_path: Path, settings: Settings, io: Io, check=check_key) -> int` with `Io(ask, ask_secret, say)`;
  setup_cli CLI: `--secrets --settings` only.

- [ ] **Step 1: Failing tests**
  - `tests/core/test_secrets_file.py`: the four `update_secrets_file` tests and the two pair tests from test_auth.py, importing from `jarvis_core.secrets_file`.
  - `tests/core/test_app.py`: `test_no_web_pages` (`/login`, `/setup`, `/status`, `/docs`, `/openapi.json` all 404; no `setup-token` file made); `test_health_full_only_for_the_server_itself` (loopback peer gets `facts`; a remote peer, also one sending `X-Forwarded-For: 127.0.0.1`, gets `{"ok": True}`: Review Focus 3); `test_old_files_with_website_keys_still_load` (secrets.toml with `web_password_hash`, `totp_seed`, settings with `web = false`: Review Focus 1, 2).
  - `tests/core/test_setup_cli.py`: the AI-keys-only tests call `run_setup(secrets_path=..., settings=..., io=...)`; `test_old_website_keys_are_kept` (`web_password_hash` in the file stays after setup writes a key); `test_core_has_no_website_libraries` (none of `argon2`, `jinja2`, `pyotp`, `multipart`, `segno` in core/pyproject.toml).
- [ ] **Step 2: Run, expect FAIL** (no `jarvis_core.secrets_file`; `/setup` route still built with web on in tests).
- [ ] **Step 3: Implement.** Delete the files above; app.py keeps `LOOPBACK = {"127.0.0.1", "::1"}` and checks `request.client.host`; drop the HTML headers middleware; `__main__` drops `restart`, `proxy_headers` and `forwarded_allow_ips`; remove `ServerSettings.web`, `Secrets.web_password_hash`, `Secrets.totp_seed` and their lines in settings.toml / secrets.example.toml; remove the five libraries and run `uv lock`.
- [ ] **Step 4:** `uv run pytest -m "not hardware" -q` PASS; `uv lock --check` PASS; `uv sync --package jarvis-core --no-dev --frozen` into a scratch venv works.
- [ ] **Step 5: Commit** `refactor(core): remove the website (login, setup, status pages and their libraries)`.

### Task 2: Installer and docs

**Files:** `server/install.sh`, `tests/deploy/test_server_scripts.py`, `README.md`, `CLAUDE.md`, `NEXT-STEPS.md`, `docs/CONTEXT.md`, `docs/build-log.md`.

- [ ] **Step 1: Failing tests:** `test_install_has_no_website_steps` also asserts `--setup-token` is not in install.sh and that it removes `"$APP/data/setup-token"` (Review Focus 4).
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement**; docs: "the website was removed 8 Dec" (CLAUDE.md layout, NEXT-STEPS row, CONTEXT decision log, build log).
- [ ] **Step 4:** full suite PASS, `shellcheck -x server/*.sh` clean.
- [ ] **Step 5: Commit** `chore: installer and docs without the website`. Ask Savan before pushing to main (CLAUDE.md).
