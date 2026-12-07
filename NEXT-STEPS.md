# Jarvis: what's built and what's left

Status on 2026-12-07. Phase 1 (foundation and voice) of `docs/superpowers/plans/2026-12-06-jarvis-p1-foundation-voice.md`.
Full design: `docs/2026-12-06-jarvis-design.md`. Master plan for all phases: `docs/superpowers/plans/2026-12-06-jarvis-master-plan.md`.
Build log with every decision (rulings R1–R36) and the deferred fixes: `docs/build-log.md`.
Everything talked about (habits, what makes this build different, layout, decisions): `docs/CONTEXT.md`.
GUI mockups: `ui/design/build-and-briefing-v1.html` and `-v2.html` (v2 is the approved one).

## Built

| Task | What | State |
|---|---|---|
| 1 | Workspace, settings and secrets | done, reviewed |
| 2 | Redaction and spoken text | done, reviewed |
| 3 | Protocol (device messages) | done, reviewed |
| 4 | AI gateway (Ollama + NVIDIA, fallback chains) | done, reviewed |
| 5 | Memory store and memory-pack import | done, reviewed |
| 6 | Retrieval (keyword + meaning search) | done, reviewed |
| 7 | Learning from conversations | done, reviewed |
| 8 | Brain, persona and core tools | done, reviewed |
| 9 | Core server and device hub | done, reviewed |
| 10 | Web login with 2-step code, setup and status page | done, reviewed |
| 11 | Agent link (PC → VPS, reconnects, "lost the server" / "back online") | built (commit d7e84a5), **review not run yet** |

Tests: 234 passed, 1 skipped (`uv run pytest -m "not hardware" -q`).

The approved 3D build-view GUI is in `ui/design/build-and-briefing-v2.html` (UI is the last phase).

## Left to do (in order)

1. **Review Task 11.** Check `agent/jarvis_agent/link.py` against the Task 11 section of the plan. Open points the implementer raised:
   the 10 s HelloAck timeout uses real time and has no test; `config.py` imports the private `_read_toml` from shared.
2. **Task 12: Agent voice out.** Piper voice + sentence chunker + interruptible player.
   - Voice model: `C:\Users\patel\Hail mary\backend\models\jarvis-high.onnx` (+ `.onnx.json`). Not in git (too big): copy it to `agent/models/`.
   - Reuse from `C:\Users\patel\New folder\anexis_voice`: `speech.py` TextToSpeech (lines 73–117), `audio.py` Player (39–110), `text.py` chunkers.
   - Deps: piper-tts, onnxruntime-gpu, soxr, sounddevice.
3. **Task 13: Agent voice in.** Mic, wake word ("hey jarvis"), VAD, turn end, speech-to-text (faster-whisper), voice loop, `scripts/latency.py`.
   `silero_vad.onnx` and `smart-turn-v3.2-cpu.onnx` are in the same Hail mary models folder.
4. **Task 14: Deploy.** `vps-install.sh` (prints the setup token), Caddyfile (cap request body size), `jarvis-core.service` (`Restart=always`), `install-pc.ps1`, README.
5. **Fix before calling Phase 1 done:** `DeviceHello.key` should be `Field(repr=False)` so the key never shows in logs. Other small deferred items are listed in `docs/build-log.md`.
6. **Whole-build review**, then the owner's night-one check on real hardware (VPS install + talking to it).

## Working on it from another machine

- Lenovo: `git clone https://github.com/kingxxasavan/jarvis.git`, install [uv](https://docs.astral.sh/uv/), then `uv sync` and `uv run pytest -m "not hardware" -q`.
- Chromebook: open the repo on github.com and press `.` for the web editor, or use a Codespace (it runs the tests too).
- Secrets never go in git: `secrets.toml` and `agent.secrets.toml` are ignored. Copy `secrets.example.toml` and fill it in on each machine.
