# Constraints every Phase 1 task obeys

## Global Constraints

**Platform and models**
- Python 3.12 only. One uv workspace with packages `shared`, `core`, `agent`. The repo layout is exactly as in
  the master plan.
- English only.
- Free keys only:
  - Ollama base URL `https://ollama.com/v1`
  - NVIDIA base URL `https://integrate.api.nvidia.com/v1`
- Default chains in `settings.toml`. These are validated against `/v1/models` at startup, never trusted
  blindly:
  - `fast = ["ollama:gemma4:31b", "nvidia:nvidia/nemotron-3-ultra-550b-a55b"]`
  - `deep = ["ollama:gpt-oss:120b", "nvidia:nvidia/nemotron-3-ultra-550b-a55b"]`
  - `embed = ["nvidia:nvidia/llama-3.2-nv-embedqa-1b-v2"]`

**Secrets**
- Secrets live only in `secrets.toml` (git-ignored; mode 600 on the VPS).
- They are never written to `os.environ`, logs, AI requests or memory.

**VPS**
- About 2 GB RAM: core must stay under 400 MB RSS. No local models on the VPS.

**Voice files** (copied in by `deploy/install-pc.ps1`, never committed)
- `C:\Users\patel\Hail mary\backend\models\jarvis-high.onnx` and `jarvis-high.onnx.json`
- `C:\Users\patel\Hail mary\backend\models\silero_vad.onnx` and `smart-turn-v3.2-cpu.onnx`
- `C:\Users\patel\Jarvis\models\whisper-large-v3-turbo`

**Behaviour**
- Spoken output passes through `to_speech()`:
  - numbers in words
  - no `/ \ \` * #` characters
  - no URLs or paths
  - lists turned into sentences
- Persona: dry, efficient British butler; "sir" sometimes, not every sentence; short; chill and composed; no
  chit-chat reply to filler; offers the next useful step.
- Barge-in threshold `barge_in_ms = 250`. Follow-up window without the wake word: `follow_up_s = 8`.
- Every outage or failure is spoken once and shown on `/status`.

## Repo layout (Phase 1 parts)
- `pyproject.toml` uv workspace at repo root; members `shared`, `core`, `agent`.
- `shared/jarvis_shared/`: config.py, protocol.py, redact.py, speech_text.py
- `core/jarvis_core/`: app.py, llm.py, notices.py, brain.py, tools.py, devices.py, auth.py, web.py, pair.py, persona.md, memory/ (store.py, pack_import.py, retrieve.py, learn.py)
- `agent/jarvis_agent/`: __main__.py, link.py, voice/, audio/, voice_loop.py
- `tests/` mirrors packages: tests/shared, tests/core, tests/agent
- Memory pack lives at `memory/memory-pack/` (pack.json: 174 facts; people.json: ids savan, chetnaben, bhaveshkumar, deval, parneel, andrew, benson, cameron, lian, rayan, landon).

## Controller rulings that bind tasks
- R1: agent entry is `agent/jarvis_agent/__main__.py`; config lives in `shared/jarvis_shared/config.py`.
- R3: `shared.config` defines `ListenSettings` (barge_in_ms=250, follow_up_s=8, wake_threshold=0.5) used inside `Settings.listen`. The agent reads `agent.toml` with `[link]` (url, device_id, role) and `[listen]` sections; its device key lives in `agent.secrets.toml`.
- R4: `Gateway` exposes its NoticeBoard as public attribute `gateway.notices`.
- R5: learn_from_turn calls retrieve with private_ok=wants_private(owner_text), others_present=False.
- R6: Brain calls Gateway.chat (with tools) each round; a round with no tool calls is the final answer, split into sentences, each through to_speech. No streaming call in P1.
- R7: Brain calls retrieve with private_ok=wants_private(text), others_present=False.
- R8: Task 10 routes live in web.py as an APIRouter; create_app includes it and gains keyword `secrets_path: Path = Path("secrets.toml")`.
- R9: `Link.send(msg) -> bool`; Link accepts injectable `clock` and `sleep` for tests.

## Environment
- Windows 11, shell is Git Bash (POSIX) or PowerShell. Python 3.12 via uv (`uv python install 3.12` if missing; system python is 3.13 and must not be used). Run tests with `uv run pytest ...`.
- Git: commit on the current branch (main). End every commit message with a blank line then:
  Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
- Never write real keys anywhere. No network calls in tests (use httpx.MockTransport / fakes).
