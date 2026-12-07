# Jarvis Phase 1: Foundation + First Voice Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** by the end of the night, the owner says "Jarvis, what do you know about Deval?" at his PC and hears the
Hail mary voice answer from a VPS brain that already knows him from the memory pack. "Remember that…" sticks,
and he can talk over Jarvis to stop him.

**Architecture:**
- The VPS runs `core`: FastAPI, an LLM gateway over the Ollama and NVIDIA free keys, a SQLite memory imported
  from the pack, and the brain loop.
- The PC runs `agent` in the `pc` role: wake word, speech-to-text, Piper voice and barge-in. It talks to core
  over one outbound WebSocket.
- `shared` holds the message protocol, redaction and spoken-text formatting.

**Tech Stack:**
- Python 3.12, uv workspace
- Core: FastAPI, uvicorn, httpx, pydantic v2, sqlite3 (FTS5), numpy, argon2-cffi, pyotp, segno
- Agent: websockets, sounddevice, onnxruntime(-gpu), openwakeword, faster-whisper, piper-tts, num2words
- Tests: pytest, pytest-asyncio
- Deployment: Caddy (TLS) on the VPS

**Spec:** `docs/2026-12-06-jarvis-design.md`. Roadmap: `docs/superpowers/plans/2026-12-06-jarvis-master-plan.md`
(its Global Constraints, layout and fixed interfaces apply here). Memory pack: `memory/memory-pack/`.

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

## Review Focus

1. **Home internet or the VPS drops mid-reply.** The agent says once "I've lost the server, sir. Still trying,"
   keeps listening for the wake word, and says "Back online" when the link returns. It must not crash or hang.
   (Test: Task 11.)
2. **Free-tier rate limits (429) or a slow provider.** The next model in the chain answers. If every model
   fails, the owner hears "My brain isn't answering right now, sir" instead of silence. (Test: Task 4.)
3. **A security code, password or API key said to Jarvis.** It's redacted before the AI, logs or memory see it.
   "Remember my code is 482913" never stores the digits. (Tests: Tasks 2 and 7.)
4. **The memory pack re-imported after the owner edits it.** No duplicate facts; changed facts update;
   facts removed from the pack are retired; learned facts survive. (Test: Task 5.)
5. **Both the PC and the Lenovo agent connected.** Only the PC answers. The Lenovo stays quiet until the PC
   disconnects. (Test: Task 9.)

---

### Task 1: Workspace, settings and secrets

**Files:**
- Create: `pyproject.toml` (workspace), `shared/pyproject.toml`, `core/pyproject.toml`, `agent/pyproject.toml`,
  `settings.toml`, `secrets.example.toml`, `.gitignore` (must list `secrets.toml`, `data/`, `agent/models/`,
  `*.sqlite`), `shared/jarvis_shared/__init__.py`, `shared/jarvis_shared/config.py`
- Test: `tests/shared/test_config.py`

**Interfaces:**
- Produces:
  - `load_settings(path: Path) -> Settings` (pydantic). Fields include:
    - `llm.chains: dict[str, list[str]]`, `llm.cooldown_s: int = 60`
    - `server.host`, `server.port = 8765`
    - `listen.barge_in_ms = 250`, `listen.follow_up_s = 8`, `listen.wake_threshold = 0.5`
    - `memory.db_path = "data/memory.sqlite"`, `memory.pack_dir`
  - `load_secrets(path: Path) -> Secrets`, with fields:
    - `ollama_api_key: SecretStr | None`, `nvidia_api_key: SecretStr | None`
    - `device_keys: dict[str, SecretStr]`
    - `web_password_hash: str | None`, `totp_seed: SecretStr | None`
  - `ConfigError(Exception)` with a `.spoken: str` attribute.

- [ ] **Step 1: Write the failing tests**

```python
def test_settings_load_defaults(tmp_path): ...  # loads repo settings.toml; chains["fast"][0] == "ollama:gemma4:31b"
def test_missing_secrets_file_is_spoken_error(tmp_path):
    with pytest.raises(ConfigError) as e: load_secrets(tmp_path / "secrets.toml")
    assert "secrets file" in e.value.spoken
def test_secret_values_never_in_repr(tmp_path):
    s = load_secrets(write_example(tmp_path, ollama="ok-123456"))
    assert "ok-123456" not in repr(s) and "ok-123456" not in str(s)
def test_secrets_not_exported_to_environ(tmp_path, monkeypatch):
    before = dict(os.environ); load_secrets(write_example(tmp_path)); assert dict(os.environ) == before
```

- [ ] **Step 2: Run `uv run pytest tests/shared/test_config.py -v`. Expected: FAIL (module missing).**
- [ ] **Step 3: Implement `config.py`** with `tomllib` + pydantic `SecretStr`. Create the workspace files and
  `uv sync`.
- [ ] **Step 4: Run the tests. Expected: PASS.**
- [ ] **Step 5: Commit** `feat: workspace, settings and secrets`

### Task 2: Redaction and spoken text

**Files:**
- Create: `shared/jarvis_shared/redact.py`, `shared/jarvis_shared/speech_text.py`
- Test: `tests/shared/test_redact.py`, `tests/shared/test_speech_text.py`

**Interfaces:**
- Produces: `redact(text: str) -> str` and `to_speech(text: str) -> str`.

`redact` replaces these with `[redacted]`:
- one-time codes: 4–8 digits, optionally split by `-` or a space, appearing within 25 characters after
  code/otp/verification/passcode/pin/2fa
- key-like tokens: `nvapi-…`, `sk-…`, `ghp_…`, or any run of 32+ base64/hex characters
- the value after `password`/`pass`/`pwd` followed by `:`/`is`

- [ ] **Step 1: Write the failing tests**

```python
assert redact("Your Discord code is 482-913") == "Your Discord code is [redacted]"
assert redact("my key is nvapi-AbC123xyz987LongKeyValue000") == "my key is [redacted]"
assert redact("password is hunter2") == "password is [redacted]"
assert redact("the essay is due at 11 on 16 Dec 2026") == "the essay is due at 11 on 16 Dec 2026"
assert redact("renewal is $89.99") == "renewal is $89.99"

assert to_speech("Renewal is $89.99.") == "Renewal is eighty-nine dollars and ninety-nine cents."
assert to_speech("You have 3.5 hours.") == "You have three point five hours."
assert to_speech("Leave at 6:42 am.") == "Leave at six forty-two am."
assert to_speech("Open https://arkia.buzz/admin") == "Open the link"
assert to_speech("- trash\n- laundry\n- water") == "Trash, laundry, and water."
out = to_speech("**Done.** Saved to `C:\\x\\y.md` and ./run.sh # ok")
assert not set(out) & set("/\\`*#")
```

- [ ] **Step 2: Run the tests. Expected: FAIL.**
- [ ] **Step 3: Implement both modules.** `to_speech` uses `num2words` and runs, in order: markdown strip, then
  URL and path removal (URL becomes "the link"; a path is dropped along with the "to"/"in" before it), then
  list-to-sentence, then money, times, decimals and integers to words.
- [ ] **Step 4: Run the tests. Expected: PASS.**
- [ ] **Step 5: Commit** `feat: redaction and spoken-text formatting`

### Task 3: Protocol

**Files:**
- Create: `shared/jarvis_shared/protocol.py`
- Test: `tests/shared/test_protocol.py`

**Interfaces:**
- Produces pydantic models, each with a literal `type` field:
  - `DeviceHello(device_id: str, role: Literal["pc","lenovo"], key: str)`
  - `HelloAck(ok: bool, voice_active: bool)`
  - `Utterance(device_id: str, utterance_id: str, text: str, wake: bool, ended_at: float)`
  - `ReplyChunk(reply_id: str, utterance_id: str, text: str, final: bool)`
  - `Interrupt(device_id: str, reply_id: str)`
  - `VoiceRole(active: bool)`
  - `ToolRequest(call_id: str, name: str, args: dict)`
  - `ToolResult(call_id: str, ok: bool, result: Any = None, error: str | None = None)`
  - `Notice(text: str, level: Literal["info","warn","error"], speak: bool)`
- Also produces `parse(raw: str) -> Message`, `dump(msg: Message) -> str` and `ProtocolError`.

- [ ] **Step 1: Write the failing tests.** Every model round-trips: `parse(dump(m)) == m`.
  `parse('{"type":"nope"}')` raises `ProtocolError`. `parse("not json")` raises `ProtocolError`.
- [ ] **Step 2: Run. Expected: FAIL.**
- [ ] **Step 3: Implement** with a pydantic discriminated union on `type`.
- [ ] **Step 4: Run. Expected: PASS.**
- [ ] **Step 5: Commit** `feat: device protocol`

### Task 4: LLM gateway

**Files:**
- Create: `core/jarvis_core/llm.py`, `core/jarvis_core/notices.py`
- Test: `tests/core/test_llm.py`, `tests/core/test_notices.py`

**Interfaces:**
- Consumes: `Settings.llm`, `Secrets` (Task 1), `Notice` (Task 3).
- Produces:
  - `NoticeBoard` (one per core process): `post(text: str, level: str = "info", speak: bool = False) -> Notice`,
    `recent(n: int = 20) -> list[Notice]`, `subscribe() -> asyncio.Queue[Notice]`. Text passes through `redact()`.
    The same text posted twice within 10 minutes is dropped. Tasks 6, 9 and 10 use it.
  - `ModelRef.parse("ollama:gpt-oss:120b") -> ModelRef(provider="ollama", model="gpt-oss:120b")`. Splits on
    the first colon.
  - `Gateway(settings, secrets, notices: NoticeBoard, transport: httpx.AsyncBaseTransport | None = None)`
  - `async Gateway.validate() -> dict[str, list[ModelRef]]`: the usable chains.
  - `async Gateway.chat(chain: str, messages: list[dict], tools: list[dict] | None = None) -> ChatResult`.
    `ChatResult` has `text: str`, `tool_calls: list[ToolCall]`, `model: ModelRef`. `ToolCall` has `id`,
    `name` and `args: dict`.
  - `async Gateway.stream(chain, messages) -> AsyncIterator[str]`
  - `async Gateway.embed(texts: list[str]) -> list[list[float]]`
  - `LLMUnavailable(Exception)`, with `.spoken = "My brain isn't answering right now, sir."`

- [ ] **Step 1: Write the failing tests** (all with `httpx.MockTransport`).

```python
async def test_falls_back_on_429(): ...      # first model 429 -> second answers; result.model is the second
async def test_falls_back_on_timeout(): ...
async def test_cooldown_skips_failed_model(): ...   # within 60 s the failed model is not tried first
async def test_all_fail_raises_spoken(): ...  # LLMUnavailable, .spoken as above
async def test_validate_drops_unknown_model(): ...  # /v1/models lacks it -> chain without it + warn Notice queued
async def test_key_only_in_auth_header_and_not_in_errors(): ...
async def test_tool_calls_parsed(): ...       # OpenAI-style tool_calls -> ToolCall(name, args dict)
def test_noticeboard_dedupes_and_redacts(): ... # same text twice in 10 min -> one entry; "code 482913" stored redacted
```

- [ ] **Step 2: Run. Expected: FAIL.**
- [ ] **Step 3: Implement `Gateway`.** Use one `httpx.AsyncClient` per provider. Time limits: 6 s to the first
  token on `fast`, 10 s on `deep`. Track cooldowns per `ModelRef`. Any exception text passes through `redact()`.
- [ ] **Step 4: Run. Expected: PASS.**
- [ ] **Step 5: Commit** `feat: LLM gateway with fallback chains`

### Task 5: Memory store and pack import

**Files:**
- Create: `core/jarvis_core/memory/__init__.py`, `store.py`, `pack_import.py`
- Test: `tests/core/test_memory_store.py`, with fixtures copied from `memory/memory-pack/pack.json` and
  `people.json`

**Interfaces:**
- Produces:
  - `Fact`: `id`, `section`, `text`, `confidence: str | None`, `source: str | None`, `private: bool`,
    `to_confirm: bool`, `origin: Literal["pack","learned","owner"]`, `retired: bool`, `updated: str`
  - `MemoryStore(path: Path)`, with:
    - `upsert_fact(f: Fact) -> Literal["added","updated","unchanged"]`
    - `retire_fact(id: str, reason: str)`
    - `get_fact(id) -> Fact | None`
    - `search_text(query: str, *, include_private: bool = False, limit: int = 20) -> list[Fact]`, using FTS5
      and skipping retired facts
    - `people() -> list[dict]`, `person(id: str) -> dict | None`
    - `add_episode(kind: str, text: str, device: str | None = None)`
    - `fact_count() -> int`
  - `import_pack(store, pack_dir: Path) -> ImportReport(added, updated, unchanged, retired)`

- [ ] **Step 1: Write the failing tests**

```python
def test_first_import_counts(store, pack): r = import_pack(store, pack); assert r.added == len(pack_facts) and r.retired == 0
def test_reimport_is_idempotent(store, pack): import_pack(store, pack); r = import_pack(store, pack); assert r.added == r.updated == 0
def test_edited_fact_updates(...)
def test_removed_pack_fact_retired_but_learned_kept(...)
def test_private_hidden_by_default(store, pack): assert all(not f.private for f in store.search_text("owes Deval"))
def test_private_found_when_allowed(...)
def test_people_imported(store, pack): assert store.person("deval")["name"] == "Deval Patel"
```

- [ ] **Step 2: Run. Expected: FAIL.**
- [ ] **Step 3: Implement.** SQLite in WAL mode with tables `facts`, `facts_fts` (FTS5, kept in sync by
  triggers), `people`, `episodes` and `embeddings(fact_id, model, vector BLOB)`. Retirement applies only to
  `origin="pack"` facts that are missing from the new pack.
- [ ] **Step 4: Run. Expected: PASS.**
- [ ] **Step 5: Commit** `feat: memory store with idempotent pack import`

### Task 6: Retrieval

**Files:**
- Create: `core/jarvis_core/memory/retrieve.py`
- Test: `tests/core/test_retrieve.py`

**Interfaces:**
- Consumes: `MemoryStore` (Task 5), `Gateway.embed` and `NoticeBoard` (Task 4).
- Produces:
  - `wants_private(query: str) -> bool`. Keywords: owe, money, paid, pay, bank, savings, adhd, health, head,
    memory problem, feel, sad, anxiety, trust, private.
  - `async retrieve(store, gateway, query: str, *, private_ok: bool, others_present: bool = False, k: int = 8) -> list[Fact]`.
    Private facts are included only when `private_ok and not others_present`.

- [ ] **Step 1: Write the failing tests.**
  - With a fake embedder, a semantic match ranks first.
  - An embed failure falls back to FTS alone (no exception), and one warn Notice is queued.
  - `others_present=True` excludes private facts even when `private_ok=True`.
  - `wants_private("how much do I owe Deval")` is True. `wants_private("what's due")` is False.
- [ ] **Step 2: Run. Expected: FAIL.**
- [ ] **Step 3: Implement.** Take the FTS top 20 and the cosine top 20 (numpy; embeddings computed lazily and
  cached by fact id and model), then merge them with reciprocal-rank fusion (k=60).
- [ ] **Step 4: Run. Expected: PASS.**
- [ ] **Step 5: Commit** `feat: hybrid memory retrieval with private gating`

### Task 7: Learning

**Files:**
- Create: `core/jarvis_core/memory/learn.py`
- Test: `tests/core/test_learn.py`

**Interfaces:**
- Produces:
  - `explicit_capture(text: str) -> str | None`. Triggers: "remember that", "remember", "note that", "don't
    let me forget", "log this". Returns the remainder, or None.
  - `async learn_from_turn(store, gateway, owner_text: str, reply_text: str) -> list[FactChange]`
  - `FactChange(kind: Literal["add","update","retire"], fact_id: str, text: str, reason: str | None)`
  - `what_learned(store, since: datetime) -> list[FactChange]`
  - Every change is logged with `store.add_episode("memory_change", ...)`.

- [ ] **Step 1: Write the failing tests.**
  - `explicit_capture("Jarvis remember that portraits are at 10 am") == "portraits are at 10 am"`
  - After capturing "remember my code is 482913", no stored fact contains "482913".
  - A fake gateway that returns malformed JSON leads to no changes and no exception.
  - A fake gateway that returns `{"add":[{"section":"Routine and habits","text":"Naps until 9 pm on Fridays"}]}`
    leads to one learned fact with `origin="learned"`.
  - `what_learned` lists it.
- [ ] **Step 2: Run. Expected: FAIL.**
- [ ] **Step 3: Implement.** Redact before anything else. The `fast` chain gets the turn plus the 8 related
  facts, with an instruction to return JSON `{add, update, retire}`. Explicit captures are stored with
  `origin="owner"` and `confidence="high"`.
- [ ] **Step 4: Run. Expected: PASS.**
- [ ] **Step 5: Commit** `feat: memory learning from conversation`

### Task 8: Brain, persona and core tools

**Files:**
- Create: `core/jarvis_core/brain.py`, `core/jarvis_core/tools.py`, `core/jarvis_core/persona.md`
- Test: `tests/core/test_brain.py`

**Interfaces:**
- Consumes: Gateway (Task 4), retrieval and learning (Tasks 6–7), `to_speech` and `redact` (Task 2).
- Produces:
  - `ToolRegistry.register(name: str, schema: dict, fn: Callable[..., Awaitable[Any]], *, yes_first: bool = False, runs_on: Literal["core","pc","lenovo"] = "core")`
  - `ToolRegistry.specs() -> list[dict]`
  - `async ToolRegistry.call(name, args) -> Any`. When `yes_first` is set, it returns `{"needs_yes": True}`
    without running. Phase 3 adds the approval flow.
  - `Session`: one shared history for the owner, the last 20 exchanges, across devices.
  - `Brain(gateway, store, registry, persona_path: Path)` with
    `async respond(text: str, session: Session, *, device: str) -> AsyncIterator[str]`, which yields
    sentence-sized chunks already passed through `to_speech`.
  - Core tools registered: `remember(text)`, `recall(query)`, `what_have_you_learned()`, `time_now()`.

`persona.md` is written from design section 8.2 and memory-pack section 9:
- dry British butler; "sir" sometimes, not every sentence
- short; chill and composed
- no chit-chat reply to filler; offers the next useful step
- speaks for the ear: no lists, no symbols
- disagrees with bad ideas

- [ ] **Step 1: Write the failing tests** (with a fake gateway).
  - A scripted tool call `recall("Deval")` followed by final text yields spoken chunks containing "Deval".
  - Exceeding `max_rounds = 6` yields "I couldn't finish that one, sir."
  - `LLMUnavailable` yields its `.spoken` text.
  - The system prompt contains the persona and the owner's name, "Savan", and contains no private fact unless
    `wants_private` is true.
  - The owner's text reaches the gateway already redacted.
- [ ] **Step 2: Run. Expected: FAIL.**
- [ ] **Step 3: Implement.** The system prompt is persona + "Now: <local time, America/New_York>" + people
  summary (owner and family) + retrieved facts. Run the tool loop on the `fast` chain. Stream the final text
  through a sentence splitter into `to_speech`. After the reply, start `learn_from_turn` without awaiting it.
- [ ] **Step 4: Run. Expected: PASS.**
- [ ] **Step 5: Commit** `feat: brain loop, persona and memory tools`

### Task 9: Core server and device hub

**Files:**
- Create: `core/jarvis_core/app.py`, `core/jarvis_core/devices.py`, `core/jarvis_core/__main__.py`
- Test: `tests/core/test_app.py`

**Interfaces:**
- Consumes: protocol (Task 3), Brain (Task 8), config (Task 1).
- Produces:
  - `create_app(settings, secrets, *, brain=None, store=None) -> FastAPI`
  - `GET /health` returns JSON: `{"providers": {...}, "facts": int, "devices": [{"id","role"}], "voice": "pc" | "lenovo" | None}`
  - `WS /ws/device`
  - `DeviceHub.voice_owner() -> str | None`: the PC if connected, else the Lenovo. On every change it sends
    `VoiceRole(active=...)` to both.
  - Startup imports the memory pack and runs `Gateway.validate()`.
  - Every `NoticeBoard` post with `speak=True` is sent to the voice-owning device as a `Notice` message.

- [ ] **Step 1: Write the failing tests** (FastAPI TestClient).
  - A wrong device key closes the socket with code 4401.
  - A good hello gets `HelloAck(ok=True)`.
  - An `Utterance` gets `ReplyChunk`s ending in `final=True`.
  - An `Interrupt` during a slow fake brain cancels it: no further chunks, and `final=True` with empty text.
  - **With PC and Lenovo both connected, the Lenovo gets `VoiceRole(active=False)`; when the PC disconnects,
    the Lenovo gets `VoiceRole(active=True)`.**
  - `/health` lists the connected devices.
- [ ] **Step 2: Run. Expected: FAIL.**
- [ ] **Step 3: Implement.** Compare keys with `hmac.compare_digest`. Run one reply task per utterance, and
  cancel it on `Interrupt` or on a newer utterance.
- [ ] **Step 4: Run. Expected: PASS.**
- [ ] **Step 5: Commit** `feat: core server and device hub`

### Task 10: Web login, setup and status page

**Files:**
- Create: `core/jarvis_core/auth.py`, `core/jarvis_core/web.py`, `core/jarvis_core/templates/{login,setup,status}.html`,
  `core/jarvis_core/pair.py`
- Test: `tests/core/test_auth.py`

**Interfaces:**
- Produces:
  - `POST /login {password, code}`: sets a session cookie (HttpOnly, Secure, SameSite=Strict, 12 h).
  - `GET /status` (login required): health, `NoticeBoard.recent(20)`, the fact count.
  - `GET/POST /setup`: available only while no password is set. It sets the password (argon2), shows the TOTP
    QR code once (segno), and accepts the Ollama and NVIDIA keys, writing them to `secrets.toml` with mode 600.
  - `python -m jarvis_core.pair <device_id> <role>` prints a new device key once and stores it in `secrets.toml`.

- [ ] **Step 1: Write the failing tests.**
  - The wrong TOTP code returns 401.
  - The 6th failure within 15 min returns 429 (locked), even with correct credentials.
  - `/status` without a session redirects to `/login`.
  - `/setup` after a password exists returns 404.
  - The cookie flags are set.
  - The stored keys file is created with mode 600 (skip the mode assertion on Windows).
- [ ] **Step 2: Run. Expected: FAIL.**
- [ ] **Step 3: Implement.** Lockout is 5 failures per IP in 15 min, plus 20 per hour globally.
- [ ] **Step 4: Run. Expected: PASS.**
- [ ] **Step 5: Commit** `feat: web login with TOTP, setup and status`

### Task 11: Agent link

**Files:**
- Create: `agent/jarvis_agent/link.py`, `agent/jarvis_agent/__main__.py`, `agent/agent.example.toml`
- Test: `tests/agent/test_link.py`

**Interfaces:**
- Consumes: protocol (Task 3).
- Produces:
  - `Link(url: str, device_id: str, role: str, key: str, on_notice: Callable[[str], None])`
  - `async Link.run()`: connects with backoff of 1, 2, 5, 10, 30, 30 … s.
  - `async Link.send(msg)`
  - `Link.inbox: asyncio.Queue[Message]`
  - Calls `on_notice("I've lost the server, sir. Still trying.")` once after more than 10 s offline, and
    `on_notice("Back online.")` once on reconnect.
- Entry point: `python -m jarvis_agent --role pc`.

- [ ] **Step 1: Write the failing tests** (a local `websockets` server).
  - The link reconnects after the server restarts.
  - The lost notice fires exactly once during a 15 s outage (with a fake clock), followed by one "Back online."
  - A message sent while offline is dropped, and `send` returns False.
- [ ] **Step 2: Run. Expected: FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run. Expected: PASS.**
- [ ] **Step 5: Commit** `feat: agent link with reconnect and outage notices`

### Task 12: Agent voice out

**Files:**
- Create: `agent/jarvis_agent/voice/tts.py`, `voice/chunker.py`, `voice/player.py`. Read
  `C:\Users\patel\New folder\anexis_voice` first and reuse its chunker and player where they fit (the owner's
  own code).
- Test: `tests/agent/test_voice_out.py`

**Interfaces:**
- Produces:
  - `SentenceChunker.feed(text: str) -> list[str]` and `flush() -> list[str]`
  - `Player.play(samples: np.ndarray, rate: int)`, `Player.stop()` (silent within 100 ms), `Player.is_playing: bool`
  - `PiperVoice(model_path: Path)`: CUDA if available, else CPU. `synth(text: str) -> tuple[np.ndarray, int]`.

- [ ] **Step 1: Write the failing tests.**
  - The chunker splits "Done. Leave at six. Mr. Haruska said hi." into three sentences.
  - It does not split "three point five" or "Mr.".
  - `Player.stop()` stops a fake output stream within 100 ms.
  - `@pytest.mark.hardware`: `PiperVoice` synthesises "Good afternoon, sir." to more than 0.5 s of audio at
    22050 Hz.
- [ ] **Step 2: Run. Expected: FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest tests/agent/test_voice_out.py -v -m "not hardware"`, then the hardware
  test on the PC. Expected: PASS.
- [ ] **Step 5: Commit** `feat: Piper voice, chunker and interruptible player`

### Task 13: Agent voice in

**Files:**
- Create in `agent/jarvis_agent/audio/`: `mic.py`, `wake.py`, `vad.py`, `turn.py`, `stt.py`, `listener.py`
- Create: `agent/jarvis_agent/voice_loop.py`, which wires the listener to the Link and the voice out
- Test: `tests/agent/test_listener.py`

**Interfaces:**
- Consumes: Link (Task 11), voice out (Task 12), `Settings.listen`.
- Produces:
  - `Listener(wake, vad, turn, stt, *, follow_up_s=8, barge_in_ms=250)`
  - `Listener.on_frame(frame: np.ndarray, now: float) -> list[Event]`. Events:
    - `WakeHeard()`
    - `UtteranceReady(text: str, wake: bool, ended_at: float)`
    - `BargeIn()`
  - Wake engine: openWakeWord `hey_jarvis`, plus a custom `models/jarvis.onnx` when present (a model trained
    on just "Jarvis"), at threshold 0.5.
  - STT: faster-whisper `whisper-large-v3-turbo` on CUDA float16, falling back to `small.en` int8 on CPU.

- [ ] **Step 1: Write the failing tests** (scripted fake engines).
  - wake, then speech, then turn end produces exactly one `UtteranceReady(wake=True)`.
  - Speech with no wake produces nothing.
  - Speech within 8 s of the last reply finishing produces `UtteranceReady(wake=False)`. After 8 s it needs the
    wake word.
  - Speech for at least 250 ms while the player is playing produces `BargeIn` (`voice_loop` then calls
    `Player.stop()` and sends `Interrupt`).
  - An empty transcript produces nothing.
- [ ] **Step 2: Run. Expected: FAIL.**
- [ ] **Step 3: Implement** the listener and `voice_loop`. Also implement `scripts/latency.py`, which prints the
  milliseconds from end-of-speech to the first audio sample, over 10 runs.
- [ ] **Step 4: Run the tests. Expected: PASS.**
- [ ] **Step 5: Commit** `feat: wake word, speech-to-text and barge-in`

### Task 14: Deploy and night-one check

**Files:**
- Create: `deploy/vps-install.sh`, `deploy/Caddyfile`, `deploy/jarvis-core.service`, `deploy/install-pc.ps1`,
  `README.md` (install and run, kept short)

**Interfaces:**
- `vps-install.sh <domain>`:
  - installs uv, Python 3.12 and Caddy
  - creates the `jarvis` user and `/opt/jarvis`
  - syncs the core package
  - installs the systemd unit
  - writes the Caddyfile (`<domain> { reverse_proxy 127.0.0.1:8765 }`)
  - prints a warning if `free -m` shows less than 1500 MB total
  - finishes by printing the `/setup` URL
- `install-pc.ps1`:
  - syncs the agent package
  - copies the voice and model files from the old folders listed in Global Constraints into `agent/models/`
  - asks for the server URL and device key once, writing `agent.toml` and `agent.secrets.toml`
  - registers a logon Scheduled Task that runs `python -m jarvis_agent --role pc`
  - re-running it repairs the install

The owner points a DNS A record for his chosen (sub)domain at the VPS himself. The script prints that
instruction if the domain doesn't resolve.

- [ ] **Step 1: Run the full suite:** `uv run pytest -m "not hardware" -q`. Expected: all pass.
- [ ] **Step 2: Install on the VPS and the PC.** Expected:
  - `/status` shows both providers OK, about 174 facts, and the PC connected.
  - Core RSS is under 400 MB (`ps -o rss`).
- [ ] **Step 3: Night-one check on the PC, by voice.** Every item must pass:
  1. "Jarvis" wakes it 10 out of 10 times from the desk chair.
  2. "What do you know about Deval?" The answer mentions brother, about twenty, college, spoken naturally with
     no digits read out as symbols.
  3. "Remember that portraits are at ten am." Then, after a new wake: "When are my portraits?" The answer says
     ten am.
  4. Talk over a long reply. It stops within about 0.3 s.
  5. Pull the network. It says the outage line once. Reconnect, and it says "Back online."
  6. `uv run python scripts/latency.py`: median at most 1500 ms.
- [ ] **Step 4: Commit** `chore: deploy scripts and phase 1 check` and tag `p1-done`.
