# Build log (Phase 1)

The controller ledger from the subagent-driven build: pre-flight checks, rulings R1–R36, task results and deferred minor fixes.

# SDD ledger — plan: docs/superpowers/plans/2026-12-06-jarvis-p1-foundation-voice.md

Spec: docs/2026-12-06-jarvis-design.md (reachable). Branch: main (owner chose main via propose_branch, 2026-12-06 21:40).
Base before Task 1: see git log (commit "chore: line endings").

## Pre-flight scan

| Pair / task | Produces vs consumes | Finding |
|---|---|---|
| Master layout vs P1 | master: agent/main.py, core/config.py; P1: agent/__main__.py, shared/config.py | conflict -> R1 |
| T1 self | creates .gitignore | .gitignore already exists at repo root with required entries -> R2 |
| T1 -> T4 | Settings.llm.chains/cooldown_s, Secrets keys | consistent |
| T1 -> T13 | Settings.listen; agent reads agent.toml (T11) | where listen settings live for agent unclear -> R3 |
| T2 -> T4/T7/T8 | redact, to_speech | consistent |
| T3 -> T4 | Notice model; NoticeBoard.post(level: str) | consistent |
| T4 -> T6 | Gateway.embed; "warn Notice queued" but retrieve() has no notices param | gap -> R4 |
| T5 -> T6 | search_text, embeddings table | consistent |
| T5/T6 -> T7 | "8 related facts" via retrieve; private_ok unspecified | gap -> R5 |
| T4 -> T8 | tool loop "on fast chain" then "stream final text"; Gateway.stream has no tools | ambiguity -> R6 |
| T6 -> T8 | private_ok / others_present for Brain | gap -> R7 |
| T8 -> T9 | Brain.respond async iterator; create_app(brain=None) | consistent |
| T9 / T10 | both define routes on the same app; T10 files omit app.py | -> R8 |
| T10 self | /setup writes secrets.toml; path not specified | -> R8 |
| T11 self | send() return type unstated; test needs fake clock | -> R9 |
| T11 -> T13 | __main__ created in T11, voice loop wired in T13 | T13 modifies agent/jarvis_agent/__main__.py |
| T12 self | tests consistent with interfaces | consistent |
| T13 self | tests consistent | consistent |
| T14 self | Steps 2-3 need VPS + owner's voice | -> R10 |
| T5 self | test person("deval") | people.json ids confirmed: savan, chetnaben, bhaveshkumar, deval, ... ; 174 facts |

## Rulings
- R1: Use `agent/jarvis_agent/__main__.py` (needed for `python -m jarvis_agent`) and `shared/jarvis_shared/config.py` (agent needs config too) — P1 plan is newer and more specific — cost if wrong: rename a file.
- R2: Task 1 keeps the existing .gitignore and only adds missing lines — it already lists secrets.toml, data/, agent/models/, *.sqlite — cost: none.
- R3: `shared.config` defines `ListenSettings`; agent reads `agent.toml` with `[link]` (url, device_id, role) and `[listen]` sections; secrets in `agent.secrets.toml` (device key) — cost: config shuffle later.
- R4: `Gateway` keeps its NoticeBoard as public attribute `gateway.notices`; retrieve() posts through it — cost: small.
- R5: learn_from_turn calls retrieve with private_ok=wants_private(owner_text), others_present=False — keeps private facts out of AI calls unless relevant — cost: slightly worse learning on private topics.
- R6: Brain uses Gateway.chat (with tools) every round; when a round returns no tool calls, its text is the final answer, split into sentences and passed through to_speech. No second streaming call in P1 — cost: higher first-audio latency; revisit if night-one latency check fails.
- R7: Brain calls retrieve with private_ok=wants_private(text), others_present=False in P1 (camera arrives in P5) — cost: none now.
- R8: Task 10 puts routes in `web.py` as an APIRouter and modifies `create_app` to include it; create_app gains keyword `secrets_path: Path = Path("secrets.toml")` — cost: small.
- R9: `Link.send(msg) -> bool`; `Link.__init__` accepts injectable `clock` and `sleep` for tests — cost: none.
- R10: Task 14 implementer writes the deploy scripts and runs the full non-hardware suite; the VPS install, the PC install and the voice check are left to the owner (they need his VPS login, domain and voice) — cost: night-one check happens with the owner.

## Tasks
Task 1: dispatched (base dbbcbde, implementer sonnet)
Ruling R11: test basenames are unique across tests/ (plan names are distinct); no tests/__init__.py needed — cost if wrong: a rename
Task 1: complete (commits dbbcbde..eab4aca, review clean; 6 minor polish items not looped)
Task 2: dispatched (base eab4aca, sonnet)
Ruling R12: paths containing spaces need not be removed by to_speech in P1 — rare in replies — cost: a path could be read aloud. pytest-asyncio loop-scope warning fixed in Task 3's dispatch.
Task 2: minor (deferred): dates like 12/06/2026 read badly; scheme-less URLs (arkia.buzz/admin) and relative paths (src/app.py) leak partially; case-sensitive 'In' before path; long unix paths redacted as keys; base64url keys with -/_ may survive; extras (ordinals, singular dollar) untested; _words bypassed for ordinals
Task 2: fix round 1/5 (3 addressed, 0 open; commits 326f484..5bbcb81)
Task 2: minor (deferred): '%' replaced before URL stripping can leave 'percent' fragments for encoded URLs; $1.5 reads 'one point five dollars'
Task 2: complete (commits eab4aca..5bbcb81, review clean after 1 fix round)
Task 3: dispatched (base 5bbcb81, sonnet)
Task 3: complete (commits 5bbcb81..02b9968, review clean)
Task 3: minor (deferred, recommend fix before merge): DeviceHello.key is a plain field so repr/log would show it — use Field(repr=False); args: dict untyped; dump may raise PydanticSerializationError; error-kind tests don't pin messages
Ruling R13: Gateway.chat is non-streaming (R6), so its time limits are total-response: fast 15 s, deep 40 s; Gateway.stream keeps the plan's first-token limits (6 s fast, 10 s deep) — a 6 s total limit would fail most tool rounds — cost: slower fallback when a provider hangs
Ruling R14: Gateway.embed(texts, *, input_type='passage'); retrieve passes 'query' for the query — NVIDIA nv-embedqa models require input_type — cost: none
Task 4: dispatched (base 02b9968, sonnet)
Task 4: implementer reports no RED captured (tests written after code); stream() mid-stream failure raises LLMUnavailable (accepted: stream unused in P1 per R6)
Ruling R15: auth-refused notice speaks (speak=True, once) — spec says every failure is spoken once — cost: one spoken line when a key is bad
Task 4: minor (deferred): dedupe ignores level/speak; subscribe() has no unsubscribe and unbounded queues (revisit in Task 10); test_falls_back_on_429 doesn't assert cooldown; no test for unknown provider in validate()
Task 4: fix round 1/5 (5 addressed, 0 open; commits 304cb24..9b7e36a)
Task 4: minor (deferred): _first_success catches AttributeError broadly (could mask bugs in call())
Task 4: complete (commits 02b9968..9b7e36a, review clean after 1 fix round)
Ruling R16: MemoryStore redacts text on every write (facts and episodes) — defense in depth for 'never stored' — cost: a pack fact with a code-like number reads [redacted]
Task 5: dispatched (base 9b7e36a, sonnet)
Task 5: complete (commits 9b7e36a..a7b4e83, review clean)
Task 5: minor (carried into Task 7): upsert_fact read-compare-write without lock; upsert can rewrite origin learned/owner->pack. minor (deferred): import not one transaction; section/source not redacted; tests touch store._db
Ruling R17: embeddings cached under the embed chain's first usable model id; vectors of a different length than the query's are ignored; retrieve() gets warm_embeddings() for startup — cost: a fallback embed model's vectors are not reused
Task 6: dispatched (base a7b4e83, sonnet)
Task 6: implementer reports no separate RED; stale-dimension cache not re-embedded (per R17)
Ruling R18: private facts are never embedded (not sent to the embed provider ahead of need); private facts reach retrieve only via FTS — spec says private facts go to the AI only when needed — cost: private facts found by keyword only
Task 6: minor (deferred): embed fallback model vectors cached under first model id; stale wrong-length vectors never re-embedded; gateway untyped (no Protocol); per-query renormalization loop; warm_embeddings errors must be surfaced by caller (Task 9)
Task 6: fix round 1/5 (5 addressed, 0 open; commits 42b1c0d..2b004eb)
Task 6: complete (commits a7b4e83..2b004eb, review clean after 1 fix round)
Ruling R19: learning may update/retire only learned and owner facts; corrections to pack facts are added as new learned facts (the owner edits the pack) — reimport would otherwise revert them — cost: possible contradicting facts until pack edited
Ruling R20: learn_from_turn skips the AI call when owner_text has fewer than 4 words or was an explicit capture; max 5 changes per turn; a learned fact is private when wants_private(its text) — saves free-tier calls — cost: tiny turns never teach
Task 7: dispatched (base 2b004eb, sonnet)
Task 7: complete (commits 2b004eb..2fff781, review clean)
Task 7: minor (deferred): skipped AI updates/retires not logged; episodes logged after all mutations (partial failure loses log); AI section not redacted; retire_fact doesn't take the store lock
Ruling R21: tool schema arg is the OpenAI function object {description, parameters}; non-core tools return {'error': ...} in P1 (dispatch arrives in Phase 3); tool exceptions become {'error': redacted message} and the loop continues — cost: none
Ruling R22: sentence splitting for the brain lives in jarvis_shared.speech_text.split_sentences (abbreviation-safe: Mr., Mrs., Dr., St., e.g., i.e.) — cost: none
Task 8: dispatched (base 2fff781, sonnet)
Task 8: implementer reports no separate RED; short report
Ruling R23: Brain stores explicit 'remember…' captures directly via remember_text before the AI call — learning skips those turns (R20), so relying on the model to call the tool could lose them — cost: none
Ruling R24: Gateway all-fail notice posts speak=False; the brain speaks LLMUnavailable.spoken in-turn; auth-refused stays speak=True — avoids the outage line twice — cost: an outage outside any turn (background learning) is only on /status
Task 8: minor (deferred): recall's private gate uses the model's query (model could unlock private facts with a keyword); tools still run on the last allowed round
Task 8: fix round 1/5 (11 addressed, 0 open; commits ef1140c..1d1b80f)
Task 8: minor (deferred): a model calling remember after R23 pre-save could store the fact twice; catch-all log content untested
Task 8: complete (commits 2fff781..1d1b80f, review clean after 1 fix round)
Ruling R25: core __main__ treats a missing secrets.toml as empty Secrets (setup mode) so /setup can run first — cost: core starts unconfigured, says so
Ruling R26: utterances from a device that isn't the voice owner are ignored; a reconnect with the same device_id replaces the old socket (old closed 4409); first message must be DeviceHello within 10 s (else 4400); bad key 4401 — cost: none
Ruling R27: /health returns the plan's JSON publicly — it holds no secrets or personal data (device ids pc/lenovo, counts, provider status) — cost: minor info exposure; final review may tighten
Task 9: dispatched (base 1d1b80f, sonnet)
Task 9: httpx2 dev dep verified (starlette 1.10 testclient requires it; author Tom Christie). Removed stray untracked red.txt.
Ruling R28: startup failures speak; undelivered spoken notices are buffered (10) and delivered to the next voice owner — spec: every failure spoken once — cost: stale notices may be spoken late
Ruling R29: uvicorn ws_max_size=64 KiB, ws_ping_interval=5, ws_ping_timeout=5 — 400 MB RSS limit and fast Lenovo takeover — cost: a slow link may be dropped sooner
Ruling R30: reviewer Minors 1-5 and test gaps upgraded into the loop because they bear on the review focus (handoff/interrupts) — cost: one more fix round
Task 9: minor (deferred): store not closed / NoticeBoard subscribed at build time (no unsubscribe); validate() delays startup up to ~30 s; /health getattr duck-typing for fakes; provider_status setdefault never downgrades and HTTP-error path untested; empty-final ReplyChunk built three times; commit trailers vary by implementer model
Task 9: fix round 1/5 (6 addressed, 0 open; commits 756866f..bf97b0a)
Task 9: minor (carried into Task 10): _flush_pending read-send-popleft race can double-send / IndexError; hub.attach outside try in device_ws; owner-change cancel without only_device. minor (deferred): unused import time in test_app; out-of-order buffered notices possible
Task 9: complete (commits 1d1b80f..bf97b0a, review clean after 1 fix round)
Ruling R31: /setup requires a one-time setup token that core writes to data/setup-token (mode 600) at startup while no password is set; the install script prints it — a public VPS setup page is otherwise claimable by anyone first — cost: one extra step for the owner
Ruling R32: lockout keys on the client IP = LAST X-Forwarded-For entry when the direct peer is loopback (Caddy overwrites XFF), else the peer address — cost: wrong if a different proxy is used
Ruling R33: setup is two-step (save pending -> confirm with a valid TOTP code, then write secrets.toml preserving device_keys, mode 600); after confirm, create_app's restart hook runs so the new keys load (systemd Restart=always) — cost: brief restart
Task 10: dispatched (base bf97b0a, sonnet)
Ruling R34: security upgrades into Task 10's loop — device keys < 16 chars rejected; fsync secrets write; TOTP replay rejection; global-lockout spoken notice; pinned forwarded_allow_ips; docs/openapi off; /health detail only for loopback or logged-in (replaces R27); no-store + anti-framing headers — internet-facing code — cost: one fix round
Task 10: minor (deferred): duplicated inline <style> across templates; broad pytest.raises in attach test; password_set() checks hash only; no request body cap (Caddy in Task 14 should set one); exit code 0 on restart requires systemd Restart=always (Task 14)
Task 10: fix round 1/5 (8 addressed, 0 open; commits 00630d1..bc2baf3)
Task 10: minor (deferred): lockout-expiry tests lost ~60 s boundary precision; correct TOTP with wrong password burns the code; no test for no-store on /setup; unused t= in test; import order; client_ip duplicates uvicorn proxy rewrite; LOCKED_NOTICE says 'an hour' for a sliding window; setup pending slot never expires
Task 10: complete (commits bf97b0a..bc2baf3, review clean after 1 fix round)
Ruling R35: Link exposes voice_active (from HelloAck/VoiceRole); close 4401 -> one spoken 'The server refused my key, sir. Run the installer again.' and retry every 60 s; websockets client ping_interval=5, ping_timeout=5, max_size=64 KiB — cost: none
Task 11: dispatched (base bc2baf3, sonnet)
Task 11: implementer DONE (d7e84a5; 234 passed, 1 skipped)
Ruling R36: a 4401 refusal is not an outage — it suppresses the 'lost the server' notice and only speaks the refused-key line; 4400/4409 use normal backoff; Link gains outage_after_s=10 kwarg for tests — cost: owner hears no 'lost' line during a key refusal (the refused line covers it)
Task 11: review dispatched (sonnet, package review-bc2baf3..d7e84a5.diff)
Task 11: review STOPPED at usage limit (no verdict yet; done in the inline run below) — was: if task-11-findings-r1.md is missing or incomplete, re-run the review package bc2baf3..d7e84a5 and re-dispatch the task reviewer (same prompt: brief, report, package, rulings R3/R9/R35/R36, focus 'VPS drop')
Task 12 prep: Piper model = C:/Users/patel/Hail mary/backend/models/jarvis-high.onnx (+ .onnx.json; silero_vad.onnx and smart-turn-v3.2-cpu.onnx also there for Task 13). Reuse from C:/Users/patel/New folder/anexis_voice: speech.py TextToSpeech (L73-117: PiperVoice.load use_cuda with CPU fallback, SynthesisConfig, synthesize->audio_float_array), audio.py Player (L39-110: thread-locked deque, read/clear/pause), text.py chunkers (L35-82 and L97-141). anexis deps: piper-tts>=1.3, onnxruntime-gpu>=1.20, soxr, sounddevice.

## Inline run, 2026-12-07 evening (Tasks 11 review to 14, executing-plans in a cloud session)

Spec: docs/2026-12-06-jarvis-design.md (reachable). Branch: claude/gifted-babbage-4w0f5i. Earlier ledger (R1–R36): docs/build-log.md.
Executor change: inline (executing-plans), cloud session, Linux container. Baseline: 235 passed (uv run pytest -m "not hardware" -q).
Pre-flight (remaining tasks): T11 Link -> T13 voice_loop (Link.inbox/send/voice_active, on_notice) consistent; T12 Player/Chunker/PiperVoice -> T13 voice_loop consistent; T3 Interrupt(device_id, reply_id) -> T13 needs reply_id from ReplyChunk: consistent; T13 -> T14 entry point python -m jarvis_agent --role pc consistent.
Task 11: review (inline self-review vs plan): interfaces match. Found: Important: acked drop retried with no delay, so a 4409 replace by a same-id device hot-loops forever -> fixed (1 s wait after an acked drop, 4409 keeps the backoff growing; tests test_drop_after_ack_waits_a_second_before_retry, test_replaced_by_same_id_backs_off_instead_of_fighting RED->GREEN). Open point 1 (hello timeout untested) -> hello_timeout_s kwarg + test_no_hello_ack_times_out_and_retries RED->GREEN. Open point 2 (_read_toml private import) -> renamed read_toml (refactor, suite green). Deferred fix DeviceHello.key repr=False -> test_device_key_never_in_repr RED->GREEN.
Task 11: Ruling R37: an acked session that drops waits 1 s before retrying (plan says nothing; the old code retried at once) — stops two same-id agents fighting — cost: reconnect after a blip is 1 s slower.
Task 11: Ruling R38: test_backoff_sequence_and_reset counted sleeps after the drop was observed (racy once a 1 s wait exists); it now counts before the drop and checks [1, 2] — same intent — cost: none.
Task 11: complete (commits d7e84a5..4bdab62, tests: uv run pytest -m 'not hardware' -q → 239 passed in 12.80s)
Task 12: Ruling R39: the owner's anexis_voice code (C:\Users\patel\New folder) is not reachable from this cloud session; chunker/player/tts written fresh to the plan's interfaces (chunker reuses shared split_sentences) — cost: his tuned player tricks are not carried over.
Task 12: Ruling R40: plain onnxruntime (CPU) instead of onnxruntime-gpu — piper-tts, openwakeword and faster-whisper all depend on onnxruntime and the two packages clash in one env; faster-whisper still uses the GPU through ctranslate2, and PiperVoice uses CUDA automatically if onnxruntime-gpu is ever installed — cost: Piper runs on the CPU (fine for this voice per the design).
Task 12: Ruling R41: openwakeword's metadata is overridden in pyproject ([[tool.uv.dependency-metadata]]) to drop tflite-runtime (Linux only, no py3.12 wheel); onnx mode is used — cost: must bump the override if openwakeword is upgraded.
Task 12: Ruling R42: Player.stop() clears the queue and aborts the stream (drops device buffers); blocksize 1024 (46 ms at 22050 Hz); no resampling (Windows MME resamples) — cost: if his device refuses 22050 Hz, add resampling.
Task 12: complete (commits 4bdab62..c006060, tests: uv run pytest -m 'not hardware' -q → 248 passed, 1 deselected in 13.51s)
Task 13: Ruling R43: "Hey Jarvis" said alone is sent as an utterance (the wake phrase is speech; the capture keeps a 0.4 s preroll) so he hears "Sir?" instead of silence; the wait-for-request path was dropped — cost: one extra AI call per bare wake.
Task 13: Ruling R44: ListenSettings.barge_in = "speech" (plan default, headphones) | "wake" (speakers: only the wake word barges in, because the mic hears Jarvis's own voice until Phase 2's echo cancelling); the installer asks — cost: on speakers he must say the wake word to stop Jarvis.
Task 13: Ruling R45: VAD uses the Hail mary silero_vad.onnx when present, else the Silero v6 model bundled with faster-whisper (supports v4/v5/v6 layouts); turn end uses smart-turn-v3.2 when present, else 0.6 s of silence; whisper uses agent/models/whisper-large-v3-turbo when present, else downloads large-v3-turbo; CUDA failure (incl. on first use) falls back to small.en int8 on the CPU — cost: none.
Task 13: Ruling R46: smart-turn features are pipecat's vendored numpy Whisper extractor (BSD-2), checked against faster-whisper's extractor (max diff 3e-7); 8 s, zero-padded at the front, as pipecat does — cost: none.
Task 13: Ruling R47: the voice loop plays only chunks of the latest utterance and drops replies that were barged in on (also re-checked after synthesis); a failed send speaks "I can't reach the server right now, sir."; errors in one message or frame are logged and the loop keeps going — cost: none.
Task 13: Ruling R48: agent gets a [voice] config (enabled, models_dir, stt_device) and a "gpu" extra (nvidia-cublas-cu12, nvidia-cudnn-cu12 on Windows; the ctranslate2 wheel only ships the cuDNN stub); stt adds their bin dirs to the DLL path — cost: ~1 GB download on the PC.
Task 13: note: test_real_models_hear_hey_jarvis_and_end_the_turn is a characterization test (written after the code) with an espeak clip; it ran here against real openWakeWord, Silero v5/v6 and smart-turn models (they skip where the models are not installed).
Task 13: complete (commits c006060..115aa78, tests: uv run pytest -m 'not hardware' -q → 296 passed, 2 deselected in 15.62s)
Task 14: Ruling R49: per R10, the VPS install, PC install and night-one voice check are the owner's; here: shellcheck clean on the bash scripts; core started fresh from a git archive in setup mode (174 facts, setup-token mode 600, /setup 200, RSS 75 MB); core-only uv sync is 96 MB with no voice packages; --fetch-models ran for real against GitHub. install-pc.ps1 was NOT executed (PowerShell download was refused in this session) — cost: a typo there shows up on his PC.
Task 14: Ruling R50: the p1-done tag waits for the owner's night-one check (plan Step 4 tags after Steps 2-3 pass) — cost: none.
Task 14: Ruling R51: the VPS gets /opt/jarvis by rsync from his clone (keeps secrets.toml, data/); uv-managed Python and cache live under /opt/jarvis; Caddy config goes in /etc/caddy/jarvis.caddy and is imported, so other sites survive; pair.sh restarts the core after adding a key — cost: none.
Task 14: Ruling R52: nvidia-cublas-cu12 / nvidia-cudnn-cu12 are normal Windows deps of the agent (not an extra): a plain uv sync or uv run would drop an extra and push whisper to the CPU — cost: ~1 GB of unused libraries on the Lenovo.
Task 14: Ruling R53: install-pc.ps1 serves both roles (-Role lenovo, -ModelsFrom); device_id = role; asks headphones y/n to set barge_in (R44); the logon task runs .venv pythonw directly (not uv run) with --log-file — cost: none.
Task 14: complete (commits 115aa78..205231a, tests: uv run pytest -m 'not hardware' -q → 301 passed, 2 deselected in 15.32s)
Final review: fresh reviewer subagent over the whole branch (review package 235-test baseline..205231a), with the plan, spec and this ledger's Ruling: lines.
Final: re-grade: reviewer Minors #6 (mic opened at "high" latency, ~0.2 s slower barge-in), #7 (the voice check closes the stream before its last word plays), #8 (logs/ not git-ignored, the log can hold what he said) and #9 (whisper writes "Thank you." from noise and sends it to the AI) are things he would notice on night one, so they entered the fix pass as Important.
Final: fixed #1 Critical echo self-talk on speakers (the mic heard the tail of Jarvis's reply after the player's queue emptied, and the gaps between sentences, and sent it back as a follow-up) — listener ignores 0.4 s after playback and doesn't count speech while Jarvis talks in "wake" mode; the voice loop's speaking state covers the whole reply (sentence being made, final chunk not yet in, audio queued) and wire() hands it to the listener — tests test_own_voice_tail_after_playback_is_not_a_follow_up, test_follow_up_still_works_once_the_echo_has_died_down, test_speaking_covers_the_whole_reply_not_just_the_queue, test_speaking_while_a_sentence_is_being_made, test_barge_in_ends_speaking, test_wire_makes_the_listener_follow_the_loops_speaking_state RED→GREEN, suite 315/315
Final: fixed #2 Important the Lenovo said "I've lost the server" at the same time as the PC — link notices are only spoken by the machine that has the voice; the PC assumes the voice until told, the Lenovo waits — tests test_link_lines_are_not_spoken_by_the_quiet_machine, test_pc_assumes_the_voice_until_told_and_lenovo_stays_quiet RED→GREEN, suite 315/315
Final: fixed #3 Important a crash under the logon task (pythonw, no console) left nothing in the log — main writes the traceback to the log and returns 1 — test test_unexpected_crash_is_written_to_the_log RED→GREEN, suite 315/315
Final: fixed #4 Important re-running install-pc.ps1 fails while the agent runs (Windows locks the .venv files) — the installer stops the "Jarvis Agent" task before uv sync — test test_pc_installer_stops_the_running_agent_before_replacing_its_files RED→GREEN (text check; the script still has not run on Windows, see R49), suite 315/315
Final: fixed #6 mic latency — Mic asks sounddevice for latency="low" — test test_mic_asks_for_low_latency RED→GREEN, suite 315/315
Final: fixed #7 the voice check clipped its last word — check() waits 0.5 s after the queue empties before closing — test test_check_lets_the_last_word_finish_before_closing RED→GREEN, suite 315/315
Final: fixed #8 logs/ not git-ignored — added — test test_agent_logs_are_never_committed RED→GREEN, suite 315/315
Final: fixed #9 whisper made-up text — segments whisper itself marks as no speech (no_speech_prob > 0.6 and avg_logprob < -1.0) are dropped — test test_whisper_drops_text_it_made_up_from_noise RED→GREEN, suite 315/315
Final: Ruling: test_follow_up_still_works_once_the_echo_has_died_down first bounded the capture's length (36 frames) and failed at 38 because the normal 0.4 s preroll of silence is in it; it now checks the capture holds exactly his 20 speech frames and none of the 64 echo frames — same intent — cost: none.
Final: minor (deferred): #5 --latency measures end of speech to player.play(), not to sound out of the speaker (optimistic by the device buffer, ~20-50 ms with low latency).
Final: minor (deferred): #10 install-pc.ps1 copying a half-copied whisper folder again nests it (Copy-Item -Recurse into an existing folder); delete agent\models\whisper-large-v3-turbo and re-run.
Final: minor (deferred): #11 if the core moves the voice away mid-sentence, the capture already under way is still sent once.
Final: Ruling: two agents with the same device id replace each other (4409) — the installer gives each machine its role as id, so this only happens if both are installed as pc; R37's growing backoff keeps it to a slow swap and the log says "replaced" — cost: wrong-role install shows up as the two taking turns.
Final: Ruling: PC offline while the Lenovo is online — the agent follows what the core says about the voice; while cut off, the PC keeps assuming it has the voice (so it can say it lost the server) and the Lenovo stays quiet until the core hands it over — cost: if both lose the server, only the PC says so.
Final: Ruling: the Lenovo keeps its mic open while it doesn't have the voice — so the hand-over is instant when the core moves the voice; frames are listened to but nothing is sent — cost: some CPU on the Lenovo and Windows' mic-in-use icon stays on.
Final: Ruling: audio device hot-plug and sleep — the mic and speaker streams are not reopened if Windows drops them; can't be seen without his hardware, so it waits for night-one evidence; README Trouble says how to restart the task — cost: after sleep or a device switch he may have to restart the task.
Final: Ruling: Task Scheduler restarts a task that fails to start, not one that exits with an error — the loop already survives bad messages and frames and the link reconnects forever, so a crash is rare; it is now written to the log and README Trouble says how to start it again — cost: after a crash Jarvis stays off until he starts the task or logs on again.
Final: Ruling: the task's -Execute path is not wrapped in quotes — Task Scheduler keeps the program path in its own field (Command), so spaces in the clone path are fine; the log path argument is quoted — cost: if wrong, the task fails to start when the repo is under a folder with a space, and the installer's last step shows it.
Final: Ruling: the frame queue is unbounded — wake and VAD take a few ms per 32 ms frame even on the Lenovo; frames that pile up during a transcription are caught up afterwards — cost: if the Lenovo can't keep up, replies get slower over time (the log shows it).
Final: Ruling: an utterance sent in the ~10-20 s before a silent drop is noticed (no close from the network, ping timeout not yet hit) is lost without "I can't reach the server" — the ping timeout bounds it and the reconnect is automatic — cost: he repeats himself once after a network blip.
Final: Ruling: Caddy's encode gzip with the WebSocket link — Caddy v2 leaves 101 Switching Protocols upgrades alone — cost: if wrong, the PC's link fails on night one and the log shows it; remove the encode line.

## Server installer, 2026-12-07 night (plan docs/superpowers/plans/2026-12-07-server-installer.md)

# SDD ledger — plan: /home/user/jarvis/docs/superpowers/plans/2026-12-07-server-installer.md
Spec: docs/superpowers/specs/2026-12-07-server-installer-design.md (approved by Savan: "It fine build it").
Executor: inline (executing-plans). Baseline: 315 passed.
Pre-flight: T2 pair.new_device_key and setup_cli module -> T3 install.sh calls `python -m jarvis_core.setup_cli --secrets --settings --setup-token`: consistent. T1 and T4 share nothing with the others.
Ruling: Savan said "build it" after the approaches; the plan is executed without a separate plan review — he asked to go now — cost: a plan detail he would change shows up in the final message instead.
Task 1: complete (commits 20ecd5a..d7b1339, tests: uv run pytest tests/core -q → 170 passed)
Task 2: Ruling: the QR is drawn compact (23 lines, half blocks) for a dark terminal; segno has no mode with fixed colours that fits an SSH window, so the seed is printed under it for a light theme or a failed scan — cost: on a light terminal he types the seed by hand.
Task 2: Ruling: setup_cli imports MIN_PASSWORD from web.py so the website and the terminal share one rule — cost: none.
Task 2: note: run for real in a pseudo terminal (hidden password not echoed, QR drawn, wrong code refused, right code taken, both device keys printed once).
Task 2: complete (commits d7b1339..046ec8d, tests: uv run pytest -m "not hardware" -q → 327 passed, 2 deselected in 16.10s)
Task 3: Ruling: run end to end in this container from a fresh copy without the pack (fake systemctl, apt-get, caddy and runuser; uv sync, rsync, useradd, chown and the core real): domain asked, scp wait (Enter before copying says not there yet, after copying takes it), setup prompts, keys printed, secrets.toml jarvis 600, 174 facts, 75 MB, /setup 404 after restart; re-run: saved domain offered, pack kept, no prompts, no new keys, one restart; no terminal: fallback printed — not covered: real systemd, real Caddy/HTTPS, apt, uv sync as the jarvis user — cost: a mistake there shows up on his VPS.
Task 3: Ruling: the no-terminal fallback warns that pair.sh replaces a machine's old key — cost: none.
Task 3: complete (commits 046ec8d..7afb500, tests: uv run pytest -m "not hardware" -q → 336 passed, 2 deselected)
Task 4: Ruling: the memory pack was sent to Savan as a zip in the chat before it left git, because a fresh clone no longer has it and a pull on an old clone deletes the files — cost: none.
Task 4: Ruling: only memory/memory-pack/ and memory/savan-memory.md leave git; docs/CONTEXT.md (his habits and routine) and test names stay public — they hold no money, accounts or private section — cost: if he minds, those docs need the same treatment.
Task 4: Ruling: the git history still holds the old memory files; rewriting it (force push of main and this branch) is irreversible and waits for his explicit OK — cost: anyone digging through old commits can still read them until then.
Task 4: complete (commits 7afb500..7bdbb35, tests: uv run pytest -m "not hardware" -q → 337 passed, 2 deselected)
Final review: self-review (no subagent: this session spawns agents only when Savan asks). Review Focus: 1 re-run (end to end run: no prompts, no new keys, pack kept), 2 Ctrl+C (test_nothing_written_if_stopped_half_way), 3 no terminal (end to end run), 4 provider down (test_key_that_cant_be_checked_is_kept), 5 SRC equals APP (test_copy_pack, test_pack_state). Secrets: password and AI keys only through getpass and secrets.toml; check_key reports only the exception type; setup runs as root with PYTHONDONTWRITEBYTECODE so no root-owned .pyc lands in /opt/jarvis. No Critical or Important findings.
Final: minor (deferred): running server/install.sh from /opt/jarvis itself with no pack prints an scp target (/opt/jarvis/memory/) his user can't write to; the README says to run it from the clone.
Final: minor (deferred): Ctrl+D at the "Press Enter" or domain prompt ends the installer without a friendly line (set -e on read's EOF).
Final: minor (deferred): the terminal QR is drawn for a dark terminal; on a light one it may not scan and he types the printed seed instead.

## SSH link, 2026-12-07 night (plan docs/superpowers/plans/2026-12-07-ssh-link.md)

Savan: "make it simpler": no website, domain, HTTPS or 2-step; his machines come in over SSH; the memory pack step never waits.

# SDD ledger — plan: /home/user/jarvis/docs/superpowers/plans/2026-12-07-ssh-link.md
Spec: docs/superpowers/specs/2026-12-07-ssh-link-design.md (approved: "Yes"). Executor: inline. Baseline: 337 passed.
Pre-flight: T1 web switch -> T2 setup_cli reads settings.server.web: consistent. T2 pair --quiet -> T3 add-device.sh: consistent. T3 add-device stdin protocol (pubkey line, then base64 tar.gz) -> T5 ps1 writes it: consistent. T4 TunnelSettings fields -> T5 ps1 writes [tunnel]: consistent.
Ruling: built straight after his "Yes" with no separate plan review — he is at the server waiting — cost: a plan detail he would change shows up in the final message.
Task 1: complete (commits 01b8305..2912363, tests: uv run pytest -m "not hardware" -q → 339 passed)
Task 2: complete (commits 2912363..0c75f62, tests: uv run pytest -m "not hardware" -q → 343 passed)
Task 3: Ruling: the pubkey check is clean_pubkey (prints the key without its comment) instead of the plan's valid_pubkey — the cleaned key is what goes in the line — cost: none.
Task 3: complete (commits 0c75f62..ae23393, tests: uv run pytest -m "not hardware" -q → 345 passed; end to end install from a fresh copy: only the two key prompts, /setup 404, no token)
Task 3: Ruling: real sshd test found "account is locked" for jarvistunnel (useradd leaves "!", sshd refuses locked users when UsePAM is off), so add-device.sh runs usermod -p '*' every time — test_add_device_flow asserts it — cost: none, the account still has no password.
Task 3: Ruling: the key line gets permitlisten="127.0.0.1:1" (port 1 can't be bound by that user) so -R opens nothing; permitlisten="none" makes sshd ignore the whole key, checked on OpenSSH 9.6 — cost if wrong: an sshd older than 7.8 (Ubuntu 18.04) refuses the key line.
Task 3: real sshd e2e (OpenSSH 9.6, port 2222): add-device over ssh prints only the 43 char key, pack received (174 facts), rerun keeps one line and the pack; tunnel key: -L to 8765 reaches /health, -L to 22 "administratively prohibited", -R refused, shell gets nologin.
Task 4: Ruling: __main__ cancels the tunnel task after stop() — stop() can land during a 30 s restart wait — cost: none.
Task 4: Ruling: added test_cancel_kills_the_child_too and test_default_spawn_pipes_stderr_only beyond the brief — the real spawn and cancel paths had no test — cost: none.
Task 4: real e2e: agent --no-voice with [tunnel] to the container sshd got hello_ack ok:true through 127.0.0.1:18765 (first link try refused while ssh came up, then fine).
Task 4: complete (commits aac4d0d..e84263a, tests: uv run pytest -m 'not hardware' -q → 355 passed, 2 deselected in 16.44s)
Task 5: Ruling: ssh.exe, ssh-keygen.exe and tar.exe are found with Get-Command first (clear message if Windows' OpenSSH client is missing); the keygen test checks Start-Process -FilePath $KeygenExe — cost: none.
Task 5: Ruling: the PC installer ends a leftover tunnel ssh (command line has 127.0.0.1:18765:) before uv sync — Stop-ScheduledTask ends pythonw but not its ssh child, which would hold the port — cost: none.
Task 5: Ruling: a non-root setup login runs add-device.sh with sudo -n — sudo can't ask a password while stdin carries the key and pack — cost: a sudo user with a password gets a clear failure and is told to use root.
Task 5: Ruling: an agent.toml without [tunnel] (the old domain config) counts as not linked, so a rerun links over SSH — cost: none.
Task 5: Ruling: the memory pack step is wrapped in try/catch (bad zip, no tar.exe: skipped, never stops the install), and the server extracts with --warning=no-unknown-keyword so a Windows tar.exe pax pack unpacks quietly (test_unpack_pack_from_windows_tar_is_quiet) — cost: none.
Task 5: note: no PowerShell parse check (running a downloaded pwsh here was refused); install-pc.ps1 is checked as text only and untested on Windows.
Task 5: complete (commits e84263a..20e5f7f, tests: uv run pytest -m 'not hardware' -q → 360 passed, 2 deselected in 15.62s)
Final review: self-review (no subagent: Savan didn't ask for one), against the Review Focus: 1 put_key twice (test + real sshd), 2 pubkey with \r (test), 3 pack paths outside memory-pack (test), 4 ssh missing or failing (tests), 5 web off after web on (test); core listens on 127.0.0.1 only.
Final: fixed sshd AllowUsers/AllowGroups without jarvistunnel gave only "Permission denied" in the agent log; add-device.sh now warns — test_add_device_warns_when_sshd_only_lets_some_users_in RED→GREEN, suite 361/361.
Final: minor (deferred): core/__main__.py comment still says "only Caddy on this host" (tunnel connections also come from 127.0.0.1; proxy headers only matter to the web login, which is off).
Final: minor (deferred): if the agent is killed outright (Task Manager, crash) its ssh child keeps port 18765 until it dies; the link still works through it and the new tunnel retries every 30 s. The PC installer ends it.
Final: minor (deferred): AllowGroups set and jarvistunnel in AllowUsers: no warning, though AllowGroups still refuses it.
Final: minor (deferred): the PC installer's address question takes IPv4 or a hostname, not an IPv6 address.

## Website removed, 2026-12-08 (plan docs/superpowers/plans/2026-12-08-remove-website.md)

Savan: "take it all out i can acess my ssh server through shelelngng either way".

# SDD ledger — plan: /home/user/jarvis/docs/superpowers/plans/2026-12-08-remove-website.md
Spec: docs/superpowers/specs/2026-12-08-remove-website-design.md (approved by Savan: "take it all out").
Executor: inline (executing-plans).
Pre-flight: T1 produces secrets_file.update_secrets_file and setup_cli with --secrets --settings only -> T2 install.sh must drop --setup-token: consistent with the plan.
Ruling: no separate plan review — he said "take it all out" and is at the server — cost: a plan detail he would change shows up in the final message.
Task 1: Ruling: proxy_headers=False is set explicitly — uvicorn's default is True and trusts X-Forwarded-For from 127.0.0.1, which is exactly where the SSH tunnel comes from — cost: none.
Task 1: Ruling: the no-proxy check went into the existing test_uvicorn_gets_ws_limits (it pinned the Caddy setting) instead of a second test starting the same entry point — cost: none.
Task 1: note: uv sync --package jarvis-core --no-dev --frozen into a fresh venv: imports fine, none of pyotp, segno, jinja2, argon2, multipart left; lock dropped 7 packages.
Task 1: complete (commits 3bdad67..b2bce51, tests: uv run pytest -m 'not hardware' -q → 323 passed, 2 deselected in 10.27s)
Task 2: note: end to end install from a fresh clone with the pack unzipped into memory/ (like Savan did), an old secrets.toml holding web_password_hash and totp_seed, and a leftover data/setup-token: pack copied, 174 facts, old secrets load, setup-token deleted, "Both AI keys are already set.", /setup /login /status 404, core 83 MB.
Task 2: complete (commits b2bce51..52d46be, tests: uv run pytest -m 'not hardware' -q → 323 passed, 2 deselected in 10.16s)
Final review: self-review (no subagent: this session spawns agents only when Savan asks). Review Focus: 1 old secrets.toml with website keys (test + end to end run), 2 settings.toml with web = false (test), 3 remote X-Forwarded-For: 127.0.0.1 (test; proxy headers off in uvicorn), 4 leftover setup-token (test + end to end run), 5 uv sync --frozen (fresh venv + end to end run). Leftover search: no website code left (the "password" hits are the redaction of things he says). No Critical or Important findings.
Final: minor (deferred): the installer prints uv's whole package list (about 30 lines) on a fresh install; uv sync -q would hide it.

## Fix, 2026-12-08: PC install failed on nvidia-cublas-cu12

Savan's first run of `deploy\install-pc.ps1`: `uv sync` stopped on `nvidia-cublas-cu12==12.9.3.13` ("doesn't have a source distribution or wheel for the current platform"). Root cause: that release ships Linux wheels only, and uv locks for every platform without checking downloads unless told which ones must work. Fix: `[tool.uv] required-environments` (64-bit Windows and x86_64 Linux) in pyproject.toml, and the two CUDA libraries limited to `platform_machine == 'AMD64'` on Windows (CUDA has no Windows on ARM), so the lock now holds 12.9.2.10, which has a win_amd64 wheel. Tests: test_every_locked_package_downloads_on_windows, test_lock_must_work_on_the_pc_and_the_server (both RED then GREEN). Checked with `uv pip compile --python-platform x86_64-pc-windows-msvc` on the exported agent list: the old lock fails with his error, the new one resolves 47 packages. The bug was there since the first PC installer (205231a); nothing had run it on Windows.
