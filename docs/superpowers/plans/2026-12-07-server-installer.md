# Server installer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `sudo bash server/install.sh` installs the core and walks through the whole setup in the terminal; the public repo carries no personal memory.

**Architecture:** The interactive setup is a small Python module in the core (`jarvis_core.setup_cli`) with its input and output injected, so it is unit tested. The bash installer moves to `server/`, with its testable pieces in `server/lib.sh`. The memory pack leaves git and reaches the server by `scp`.

**Tech Stack:** Python 3.12, pyotp, segno (terminal QR), httpx, argon2 (existing `hash_password`), bash, rsync.

**Spec:** `docs/superpowers/specs/2026-12-07-server-installer-design.md`

## Global Constraints

- Secrets never in env vars, command line arguments, logs or git. Hidden prompts (getpass) for the password and AI keys.
- Only Ollama (`https://ollama.com/v1`) and NVIDIA (`https://integrate.api.nvidia.com/v1`), read from settings.toml `[providers]`.
- Password at least 12 characters (`web.MIN_PASSWORD`). Device ids `pc` and `lenovo`.
- An update never deletes `/opt/jarvis/secrets.toml`, `/opt/jarvis/data/` or `/opt/jarvis/memory/memory-pack/`.
- Test first for every change. Bash: `shellcheck` clean.

## Review Focus

1. Re-running on a set-up server: no password prompt, no new device keys, pack kept.
2. Ctrl+C half way through the setup: nothing written, re-run starts the setup again.
3. stdin not a terminal (piped): the setup is skipped and the web fallback is printed.
4. The provider can't be reached during the key check: the key is kept, setup goes on.
5. Running the installer from /opt/jarvis itself (SRC equals APP): the pack check still works.

---

### Task 1: Core treats a missing memory pack calmly

**Files:** Modify `core/jarvis_core/app.py` (startup_work). Test: `tests/core/test_app.py` (or the file that already covers startup notices).

- [ ] **Step 1: Failing test** `test_missing_memory_pack_is_a_calm_warning`: settings.memory.pack_dir points at an empty tmp dir; after startup the notices hold `"I don't have your memory pack yet, sir."` at level `"warn"` and no `"error"` notice mentions the pack.
- [ ] **Step 2: Run it, expect FAIL** (today: an error notice "Memory pack import failed: ...").
- [ ] **Step 3:** In startup_work, if `Path(pack_dir) / "pack.json"` does not exist, post `NO_PACK = "I don't have your memory pack yet, sir."` as `"warn"` and skip the import. Other import errors keep the existing error notice.
- [ ] **Step 4: Run** `uv run pytest tests/core -q`, expect PASS.
- [ ] **Step 5: Commit** `feat(core): a missing memory pack is a calm warning`.

### Task 2: Terminal setup (`jarvis_core.setup_cli`) and shared device keys

**Files:** Create `core/jarvis_core/setup_cli.py`. Modify `core/jarvis_core/pair.py`. Test: `tests/core/test_setup_cli.py`, `tests/core/test_pair.py` (existing or new).

**Interfaces (produces):**
- `pair.new_device_key(secrets_path: Path, device_id: str) -> str` writes the key into secrets.toml and returns it; `pair.main` uses it.
- `setup_cli.Io` dataclass: `ask(prompt) -> str`, `ask_secret(prompt) -> str`, `say(text) -> None`, `show_qr(uri) -> None`.
- `setup_cli.check_key(base_url: str, model: str, key: str, *, transport=None) -> tuple[str, str]` returning `("ok", "")`, `("refused", "HTTP 401")` or `("unknown", reason)`. One POST `chat/completions`, `max_tokens` 1, 15 s timeout. Only 401 and 403 count as refused.
- `setup_cli.first_model(settings: Settings, provider: str) -> str | None`: the first model of that provider in `fast`, else in any chain.
- `setup_cli.run_setup(*, secrets_path, settings, setup_token_path, io, check=check_key, devices=("pc", "lenovo")) -> int`
- `python -m jarvis_core.setup_cli --secrets P --settings P --setup-token P` (main builds Io from input/getpass/print and segno `terminal(compact=True)`).

- [ ] **Step 1: Failing tests**, each with a scripted Io (queues of answers, a list of what was said) and a fake `check`:
  - `test_full_setup_writes_everything_once`: password typed twice, the right TOTP code (`pyotp.TOTP(seed).now()` with the seed taken from the URI passed to show_qr), Ollama and NVIDIA keys. Afterwards secrets.toml has a `web_password_hash` that `verify_password` accepts, the `totp_seed`, both keys and device keys for pc and lenovo; the setup token file is gone; returns 0.
  - `test_short_or_mismatched_password_is_asked_again`: "short", then two different 12+ ones, then a matching pair; the hash matches the last.
  - `test_wrong_code_is_asked_again`: "000000" then the right code.
  - `test_refused_key_is_asked_again_and_blank_skips`: check says refused for the first Ollama key; the second answer is blank: no `ollama_api_key` in the file.
  - `test_key_that_cant_be_checked_is_kept`: check returns `("unknown", "timeout")`: the key is saved.
  - `test_already_set_up_only_adds_missing_device_keys`: the file has a hash and a pc key: no prompts asked, the pc key is unchanged, a lenovo key is added.
  - `test_nothing_written_if_stopped_half_way`: `ask_secret` raises KeyboardInterrupt at the NVIDIA key: secrets.toml doesn't exist.
  - `test_secrets_never_said`: in the full run, no said line contains the password or either AI key; each device key is said exactly once.
  - `test_check_key_reads_the_status`: with `httpx.MockTransport`: 200 gives ok, 401 refused, 500 and a `ConnectError` unknown; the request carries `Authorization: Bearer <key>`, `max_tokens == 1` and the model.
  - `test_first_model_prefers_fast`: with the repo's settings.toml, ollama gives `gemma4:31b`, nvidia gives `nvidia/nemotron-3-ultra-550b-a55b`.
  - `test_pair_new_device_key_merges`: keeps other keys, returns a 43-char urlsafe key.
- [ ] **Step 2: Run** `uv run pytest tests/core/test_setup_cli.py tests/core/test_pair.py -q`, expect FAIL (module missing).
- [ ] **Step 3: Implement.** TOTP: `pyotp.TOTP(seed).verify(code, valid_window=1)`. Password, seed and keys go in one `update_secrets_file` call after the last prompt; then device keys; then the token file is deleted. Seed is also said as text for manual entry.
- [ ] **Step 4: Run** `uv run pytest -m "not hardware" -q`, expect all PASS.
- [ ] **Step 5: Commit** `feat(core): terminal setup (password, 2-step code, AI keys, device keys)`.

### Task 3: `server/` folder and the all in one installer

**Files:** `git mv deploy/vps-install.sh server/install.sh`, `deploy/pair.sh server/pair.sh`, `deploy/Caddyfile server/Caddyfile`, `deploy/jarvis-core.service server/jarvis-core.service`. Create `server/lib.sh`. Test: `tests/deploy/test_server_scripts.py` (runs the lib functions with bash against tmp dirs).

**Interfaces (server/lib.sh, sourced by install.sh):**
- `valid_domain D` exit status. `saved_domain FILE` prints the site address from a jarvis.caddy file.
- `sync_code SRC APP` rsync with the old excludes plus `memory/memory-pack/` and `memory/savan-memory.md`.
- `pack_state SRC APP` prints `clone`, `server` or `missing` (clone wins). `copy_pack SRC APP` copies the clone's pack into APP.
- `scp_hint SRC USER HOST` prints `scp -r memory-pack USER@HOST:SRC/memory/`.

- [ ] **Step 1: Failing tests:** `test_sync_keeps_server_only_files` (APP's secrets.toml, data/x, memory/memory-pack/pack.json survive a sync from a SRC without them; SRC code files arrive); `test_pack_state` (three cases, plus SRC equal to APP with a pack gives `clone`); `test_copy_pack`; `test_saved_domain` (`jarvis.example.com {` line gives `jarvis.example.com`); `test_valid_domain` (good, `bad domain`, `-x.com`); `test_scp_hint`; `test_install_runs_terminal_setup_only_on_a_terminal` (text: the `setup_cli` call sits inside a `[ -t 0 ]` branch); `test_paths_moved` (old deploy files gone, new ones exist, install.sh and pair.sh point at `server/`).
- [ ] **Step 2: Run**, expect FAIL.
- [ ] **Step 3: Implement** lib.sh and rewrite install.sh: domain (arg, else asked with the saved one as default), checks, packages, user, `sync_code`, memory pack (copy, keep, or print `scp_hint` with `${SUDO_USER}` and the domain/IP and wait for Enter or `skip`), uv sync, service, Caddy, DNS check, wait for /health, then on a terminal run `setup_cli` as root from APP, `chown jarvis:jarvis` + `chmod 600` the secrets file, restart, wait for /health, print the next steps for the PC. Without a terminal print the web `/setup` and `server/pair.sh` lines. pair.sh paths updated to `server/`.
- [ ] **Step 4: Run** the tests and `shellcheck server/*.sh`, expect PASS and no output.
- [ ] **Step 5: Commit** `feat(server): one installer that installs and sets up`.

### Task 4: Memory out of git, docs

**Files:** `.gitignore`, `memory/` (untrack), `README.md`, `CLAUDE.md`, `NEXT-STEPS.md`, `docs/build-log.md`. Test: `tests/deploy/test_deploy_files.py`.

- [ ] **Step 1: Failing test** `test_personal_memory_is_not_in_git`: `git ls-files memory/memory-pack memory/savan-memory.md` is empty and `git check-ignore -q memory/memory-pack/pack.json` succeeds.
- [ ] **Step 2: Run**, expect FAIL.
- [ ] **Step 3:** Zip the pack for Savan (sent in the chat), then `git rm -r --cached memory/memory-pack memory/savan-memory.md` and ignore them. README server section becomes the clone + `sudo bash server/install.sh` flow with the scp step; CLAUDE.md commands and layout; NEXT-STEPS; build-log rulings.
- [ ] **Step 4: Run** `uv run pytest -m "not hardware" -q`, expect all PASS.
- [ ] **Step 5: Commit** `chore: memory pack out of git; docs for the server installer`, then push the branch.
