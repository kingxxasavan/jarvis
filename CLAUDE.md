# Jarvis

Savan's personal Jarvis: a voice-first assistant spread over three machines (Ubuntu VPS = brain and memory, main Windows PC = voice and PC control, old Lenovo = camera and backup voice).

## Read first

1. `docs/CONTEXT.md`: everything decided so far, Savan's habits, what makes this build different, the interface, open questions.
2. `NEXT-STEPS.md`: what is built and what is left, in order.
3. `docs/2026-12-06-jarvis-design.md`: the approved design (the authority when documents disagree).
4. `docs/superpowers/plans/`: the master plan (all phases) and the Phase 1 task plan.
5. `docs/build-log.md`: every ruling (R1–R53, plus the server installer run) and the deferred small fixes.
6. `docs/build-process/`: the global constraints and the rules implementers and reviewers followed.

## Hard rules

- AI: free Ollama (`https://ollama.com/v1`) and NVIDIA (`https://integrate.api.nvidia.com/v1`) keys only.
- No account tokens, OAuth or stored passwords for his accounts. Use saved browser sessions he logs into once.
- Secrets live only in `secrets.toml` / `agent.secrets.toml` (git-ignored). Never in env vars, logs, AI requests, memory or commits.
- Reuse existing GitHub code where it fits. The UI is built last; the approved look is in `ui/design/`.
- Test first (RED, then GREEN) for every change.

## Commands

- Install: `uv sync`
- Tests: `uv run pytest -m "not hardware" -q` (hardware tests need the PC's mic, speakers and GPU)
- Core server: `uv run python -m jarvis_core`
- PC agent: `uv run python -m jarvis_agent --role pc` (`--no-voice` link only, `--check` voice check)
- Install: VPS `sudo bash server/install.sh` (installs, asks only the AI keys); PC `deploy\install-pc.ps1` (asks the server IP and root password once, links over SSH); Lenovo `deploy\install-pc.ps1 -Role lenovo`

## Layout

- `shared/jarvis_shared`: config, protocol, redaction, spoken-text helpers.
- `core/jarvis_core`: VPS server (AI gateway, memory, brain, device hub). No website: it was removed on 8 Dec; devices come in over SSH.
- `agent/jarvis_agent`: Windows agent: link to the VPS through its SSH tunnel (`tunnel.py`), `voice/` (Piper, player), `audio/` (mic, wake word, VAD, turn end, whisper, listener), `voice_loop.py`.
- `server/`: `install.sh` (install + AI keys), `add-device.sh` (the PC installer runs it over SSH: tunnel key, memory pack, device key), `lib.sh` (their tested helpers), systemd unit.
- `deploy/`: `install-pc.ps1` (PC and Lenovo). Setup steps are in `README.md`.
- `scripts/latency.py`: end of speech to first sound, 10 runs.
- `memory/`: `build_pack.py`. The memory pack about Savan (`memory/memory-pack/`, `savan-memory.md`) is private and git-ignored (the repo is public); the PC installer sends it over SSH.
- `tests/`: shared, core and agent tests.

## Working with Savan

- He builds late at night. If a build isn't useful that same night, he tends not to come back to it, so finish usable pieces.
- Plain, short explanations. Don't move or rename the project without asking. Ask before pushing.
