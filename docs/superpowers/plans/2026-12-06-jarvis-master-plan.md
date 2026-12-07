# Jarvis: Master Build Plan

> **For agentic workers:** this is the roadmap. Each phase is built from its own detailed plan
> (`2026-12-06-jarvis-pN-*.md`) with superpowers:subagent-driven-development or superpowers:executing-plans.
> Write the next phase's detailed plan only when the previous phase passes its night-one check, so it can use
> the real interfaces.

**Goal:** the complete Jarvis from the design: a VPS brain with memory, the voice on the PC and the Lenovo, full
PC control, school/work/email through saved browser sessions, camera and coach, 3D creation, and, last, the
cinematic interface.

**Spec:** `docs/2026-12-06-jarvis-design.md` (approved 2026-12-06). Memory pack: `memory/memory-pack/`.

## Global Constraints (every phase)

**Languages and models**
- English only.
- Python 3.12, managed with `uv`, in one repo with three packages: `core` (the VPS), `agent` (Windows: PC and
  Lenovo roles) and `shared` (protocol and config). The interface comes last, as `ui/` (three.js + Vite).
- **Free API keys only:** the Ollama cloud key (`https://ollama.com/v1`) and the free NVIDIA key
  (`https://integrate.api.nvidia.com/v1`). Both use OpenAI-compatible chat. No paid services.
- Model ids come from config and are checked against each provider's live `/v1/models` at startup. They are
  never hard-coded.

**Accounts and secrets**
- **No account API tokens, OAuth apps or stored passwords.** Every account goes through Jarvis's own saved
  browser profile (Playwright persistent context), logged into once by the owner himself.
- The only secrets Jarvis holds: the two AI keys, the per-device pairing keys, the web login's password hash
  and its TOTP seed.
- Secrets never appear in logs, chat, AI requests or memory. Security codes (4–8 digit one-time codes) and
  anything that looks like a key or password are redacted before text reaches the AI, logs or memory.

**Machines**
- The VPS has about 2 GB of RAM and no GPU. Nothing heavy runs there: no local models, no Chromium.
- PC: Windows 11, i5-7600, 16 GB, RTX 3050 6 GB (CUDA available).
- Lenovo: Windows. Old CPU, so measure before choosing models.
- The PC and Lenovo only connect **out** to the VPS (WebSocket over TLS). They never listen for inbound
  connections.

**Voice**
- Hail mary's voice: `C:\Users\patel\Hail mary\backend\models\jarvis-high.onnx` + `.json` (Piper).
- Reuse `silero_vad.onnx` and `smart-turn-v3.2-cpu.onnx` from the same folder, and
  `C:\Users\patel\Jarvis\models\wespeaker_resnet34_LM.onnx` and `whisper-large-v3-turbo`.

**Behaviour**
- Only the owner commands Jarvis.
- Say-yes-first actions: delete or uninstall, submit schoolwork, send email, push a site live, money.
- Latency target: speech starts within about 1.5 s of the owner finishing a short request on the PC.
- Spoken text: numbers said naturally, no symbols, paths or code read aloud, no spoken lists, short.
- Every failure is reported out loud and on the status page. Nothing fails silently.

**Reuse**
- Reuse proven GitHub code (openWakeWord, faster-whisper, piper-tts, silero-vad, Smart Turn, InsightFace,
  Playwright, OpenSCAD, TripoSR) and the owner's earlier builds:
  - `C:\Users\patel\New folder` (the Anexis voice: barge-in, sentence chunker, player)
  - `C:\Users\patel\Hail mary\backend\jarvis`
  - `C:\Users\patel\Jarvis\jarvis\hearing`

  Check the licence before copying any code.

**Order**
- **The cinematic interface is the last phase.** Until then: voice plus a plain status page.

## Repository layout (fixed for all phases)

```
jarvis/                         repo root (location chosen at execution; not inside the old builds)
  pyproject.toml                uv workspace
  settings.toml                 all non-secret settings
  shared/jarvis_shared/         protocol.py (messages), redact.py, speech_text.py
  core/jarvis_core/             VPS: app.py, config.py, llm.py, brain.py, tools.py, devices.py, auth.py,
                                memory/ (store.py, pack_import.py, retrieve.py, learn.py),
                                school/, email/, coach/, camera/, fabricate/ (later phases)
  agent/jarvis_agent/           Windows: main.py, link.py, roles.py, audio/, voice/, control/, browser/,
                                camera/ (later phases)
  deploy/                       vps-install.sh, Caddyfile, jarvis-core.service, install-pc.ps1, install-lenovo.ps1
  ui/                           last phase
  tests/                        mirrors the packages
```

## Phases

| # | Phase | Delivers, and what's useful the night it's done | Detailed plan |
|---|---|---|---|
| 0 | Memory pack | Done: 174 facts plus people.json. | — |
| 1 | **Foundation + first voice** | VPS brain with the LLM gateway, memory imported from the pack and learning; device link; web login; PC agent with wake word, speech-to-text, Piper voice and basic barge-in. **Night one:** "Jarvis, what do you know about Deval?" works by voice on the PC, and "remember that…" sticks. | `2026-12-06-jarvis-p1-foundation-voice.md` |
| 2 | Listening that doesn't miss | Voiceprint, PC system-audio cancellation (WASAPI loopback reference), noise suppression, conversation mode without the wake word, new command or mind-change mid-reply, quiet hours, the Lenovo voice role and PC/Lenovo handoff (one mic at a time). **Night one:** YouTube playing, and Jarvis still only answers the owner. | written after P1 |
| 3 | PC control | Apps and windows, winget installs and uninstalls, settings, game mode, power, files with secret-safe copying, the privileged helper (no UAC prompts), the saved-session browser (sites, ad skipping), the yes-first approval flow, do-not-disturb during games and calls (notices on the Lenovo screen), and the 3 am shutdown. **Night one:** "install Epic," "close Discord," "game mode," "shut down." | written after P2 |
| 4 | School, work and email | Saved-session readers for Canvas (the whole site, synced and indexed), Infinite Campus (A/B days, grades, missing work, attendance), AP Classroom (hands-free answer clicking and photo upload), UKG Pro shifts, Google Docs and Drive, and Gmail (triage, bills with live-checked advice, spam to Trash, codes read out but never stored). Research with guideline checks. The coding chain to Claude Code. The arkia.buzz reader (design 8.11): metrics, accounts, reports, warnings, calendar, tasks and friends' messages from the saved session plus the Vercel dashboard, merged into one "coming up" list. **Night one:** "what's due?", "how's the site doing?", plus the ISP research flow. | written after P3 |
| 5 | Camera, coach and briefings | Lenovo vision: faces from people.json photos, arrival greeting, automatic away mode with a timeline, lip activity fed into P2's attention, drawer and closet inventory, "where's my ___," photo capture. Coach: naps with deadline-aware wake-ups, morning briefing, wake-up briefing, nudges (water, chores, waking the parents, exercise, dinner, scroll-break), life admin (oil change, portraits on 16 Dec, festivals). **Night one:** walk in and get "Good afternoon, sir," then the briefing. | written after P4 |
| 6 | 3D creation | Idea to OpenSCAD parts, rendered to STL, live part prices; photo to 3D (TRELLIS on NVIDIA, TripoSR fallback on the 3050); cutting into pieces; a plain web viewer. **Night one:** "model this" with the Hershey's bar. | written after P5 |
| 7 | Cinematic interface | Black and cyan WebGL HUD on the PC (app window) and on the VPS (behind the login): main HUD, build view and briefing (as in mockup v2), away timeline, People, Memory, tasks, setup and health. | written after P6 |
| 8 | Done check | Runs every scenario from design section 10 on the real machines and fixes whatever fails. | checklist only |

## Interfaces fixed now (all phases build on these)

- **Device link:** each agent opens `wss://<vps-domain>/ws/device`. Its first message is
  `DeviceHello(device_id, role, key)`, where role is `"pc"` or `"lenovo"`. Messages are JSON, defined in
  `shared/jarvis_shared/protocol.py`. Tools that act on a machine are sent to it as `ToolRequest` messages and
  answered with `ToolResult`.
- **Tools:** each tool is registered in core with a name, a JSON schema, `yes_first: bool`, and
  `runs_on: "core" | "pc" | "lenovo"`.
- **Memory:** a single SQLite file on the VPS at `data/memory.sqlite`. The memory pack's `pack.json` and
  `people.json` are the import format, and exporting back to that format is supported.
- **Settings and secrets:**
  - `settings.toml` (committed) holds everything that isn't a secret.
  - `secrets.toml` (git-ignored, mode 600 on the VPS) holds the secrets.
  - Keys are read into a config object, never into `os.environ`.
