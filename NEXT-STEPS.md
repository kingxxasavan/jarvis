# Jarvis: what's built and what's left

Status on 2026-12-07 (evening). Phase 1 (foundation and voice) of `docs/superpowers/plans/2026-12-06-jarvis-p1-foundation-voice.md`
is **code complete**. What's left is installing it and the night-one check on the real machines.
Full design: `docs/2026-12-06-jarvis-design.md`. Master plan for all phases: `docs/superpowers/plans/2026-12-06-jarvis-master-plan.md`.
Build log with every decision (rulings R1–R53) and the deferred fixes: `docs/build-log.md`.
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
| 10 | Web login with 2-step code, setup and status page | done, reviewed; removed 8 Dec (not needed with SSH) |
| 11 | Agent link (PC → VPS, reconnects, "lost the server" / "back online") | done, reviewed (fixed a reconnect hot loop) |
| 12 | Voice out: Piper voice, sentence chunker, interruptible player | done |
| 13 | Voice in: mic, "hey jarvis" wake word, Silero VAD, smart-turn, faster-whisper, listener, voice loop, latency script | done |
| 14 | Deploy: server installer, `pair.sh`, Caddyfile (both gone since the SSH link), systemd unit, `install-pc.ps1` (PC and Lenovo), README | done |
| + | One-command server install with the setup in the terminal (`server/install.sh`); memory pack out of git | done |
| + | SSH link instead of a public website: no domain, HTTPS, password or 2-step; the agent keeps an SSH tunnel, the PC installer pairs over SSH and sends the memory pack | done |

Tests: `uv run pytest -m "not hardware" -q` (all pass). The hardware tests (real Piper voice, whisper on the GPU) run on the PC.
The wake word, Silero and smart-turn models were also run for real on a recorded "Hey Jarvis" clip.

## Left to do (in order)

1. **Install it** (README.md): VPS first (`git clone`, then `sudo bash server/install.sh`: it installs and
   asks only the Ollama and NVIDIA keys), then the PC (`deploy\install-pc.ps1`: asks the server IP and the
   root password once, sends the memory pack from `Downloads\jarvis-memory-pack.zip`), then the Lenovo
   (`install-pc.ps1 -Role lenovo -ModelsFrom <copy of agent\models>`).
   The memory pack is not in git any more (the repo is public): keep the copy on the PC.
   Old memory files are still in the git history until Savan OKs a history rewrite.
   `install-pc.ps1` has not been run on Windows yet: if it trips, the error says where.
2. **Night-one check** (README "Night-one check", plan Task 14 Step 3). When all six pass, tag `p1-done`.
3. If latency is over 1500 ms: the brain answers in one non-streamed call per round (ruling R6); streaming the
   final round is the first thing to try.
4. Then Phase 2 (listening that doesn't miss: voiceprint, PC echo cancelling so talking over him works on
   speakers, noise suppression, Lenovo handoff polish). Write its plan first.

Small deferred items are listed in `docs/build-log.md`.

## Working on it from another machine

- Lenovo: `git clone https://github.com/kingxxasavan/jarvis.git`, install [uv](https://docs.astral.sh/uv/), then `uv sync` and `uv run pytest -m "not hardware" -q`.
- Chromebook: open the repo on github.com and press `.` for the web editor, or use a Codespace (it runs the tests too).
- Secrets never go in git: `secrets.toml` and `agent.secrets.toml` are ignored. Copy `secrets.example.toml` and fill it in on each machine.
