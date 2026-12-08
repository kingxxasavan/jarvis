# Jarvis: the full context

Everything Savan and Claude worked out on 6–7 December 2026, so the project can be picked up anywhere (Lenovo,
school Chromebook, a new Claude session) without the chat history.

## 1. Read this first

Jarvis is Savan's own movie-style butler: a voice assistant that knows him deeply, controls his PC and sites,
watches his room, briefs him like in Iron Man, and shows everything on a cinematic black-and-cyan interface.

| What | Where |
|---|---|
| Approved design (the authority) | `docs/2026-12-06-jarvis-design.md` |
| All phases | `docs/superpowers/plans/2026-12-06-jarvis-master-plan.md` |
| Phase 1 task plan | `docs/superpowers/plans/2026-12-06-jarvis-p1-foundation-voice.md` |
| What's built / what's left | `NEXT-STEPS.md` |
| Every build ruling (R1–R53), deferred fixes | `docs/build-log.md` |
| Rules the builders followed | `docs/build-process/` |
| Everything about Savan (people, school, routine, room, taste) | `memory/memory-pack/` and `memory/savan-memory.md` |
| GUI mockups | `ui/design/build-and-briefing-v1.html`, `-v2.html` (v2 approved) |

## 2. Savan and how he works

Full detail is in the memory pack (files 01–19). The parts that shape the build:

- **School:** Palisades High School. A/B days: doors 6:45, class by 7:30; no first block on some days (leaves 8:20),
  otherwise leaves about 6:42; home about 2:30; homeroom on Thursday. AP Research (his ISP project), AP Lit
  (starting poems), Python class. Uses Canvas, Google Docs (where he writes most), College Board. Colleges in mind:
  UNC, NC State, a direct-admission Western school.
- **Work:** Carowinds, hours change by day; schedule in the UKG Pro app.
- **Daily pattern:** crashes and sleeps after school (about 5 hours, wakes around 8–9 pm), no fixed bedtime,
  alarm at 7:30 or 5:40 depending on A/B day. Parents are often at work in the afternoon; dinner around 7 when
  they're home, otherwise whenever.
- **Habits he wants Jarvis to work on:** no exercise, too much screen time, barely drinks water (has a bottle now),
  misses deadlines, sleeping after school, clothes left on the bed for two weeks, gets yelled at to go outside and
  do chores (laundry, sweeping, trash).
- **Games:** Valorant and Fortnite, depending on whether he has stuff to do.
- **Memory:** he says he has terrible memory and ADHD. "Where's my wallet / earbuds" (usually on the bed) is a real
  need; he wants photos of each closet and drawer so Jarvis knows where every piece of tech is.
- **Home:** from India (moved around 2016), speaks Hindi with family and friends at home, English at school. Lives
  with mom, dad and an older brother in college (details in memory pack `02-people.md`). Celebrates the festivals.
- **Friends he talks to most:** Andrew, Parneel and Benson (who they are: memory pack `02-people.md`).
- **His room:** desk by the window, 165 Hz monitor, six laptops, Oholo smart glasses, a smartwatch, headphones, PC
  on a wooden plate under the desk (memory pack `11-...`).
- **How he builds:** late at night, often until 3 am. His own words on why past Jarvis builds died: "mostly its
  usefulness on the first day cause I create it at like 3 in the morning so I don't have energy to look at it
  again then just say I do it later." So every build session must end with something usable that night.
- **What he wants from a build:** "the absolute complete build so only thing left is bugs, errors and check, and
  some new features to implement."
- **How he likes Claude to work:** keep building without check-ins, use subagents to save usage, don't move or
  rename the project folder, push to GitHub (kingxxasavan/jarvis) so he can work from the Lenovo and the school
  Chromebook, short plain answers.

## 3. What makes this Jarvis different

**From his earlier attempts:**

| Attempt | What it was | What went wrong |
|---|---|---|
| `C:\Users\patel\Hail mary` (1 Nov) | Huge: Supabase, React HUD, autonomy | Too big to be useful on night one |
| `C:\Users\patel\Jarvis` (25–26 Nov) | Strict "Law of the House", DeepSeek, XTTS voice clone, no UI | Not usable fast enough |
| anexis (`C:\Users\patel\New folder\anexis_voice`, and the old code in this GitHub repo) | Voice engine and server | The wake word "kept missing, sometimes takes a couple tries to even realize" |

Only the Hail mary **Piper voice** (`jarvis-high.onnx`) and some anexis voice code are carried over.

**From ordinary assistants:**

- A butler "who understands my next move before me having to say it". It knows his schedule, habits, people and
  projects before he says anything (the memory pack was built first, and it's portable to other projects).
- **Ready to go, full control:** "has full control everything and can do anything".
- **Briefings, not pings.** No phone notifications. When he walks in ("I take my hoodie off"), the Lenovo sees him:
  "Welcome back sir, how was school?" Then what happened while he was out ("your brother came in at 3:12 and took the
  keyboard"). A morning briefing like Iron Man every day, whatever the day.
- **It acts on what he says.** "Bullcrap like usual" doesn't need a reply, because he'll follow up with what to
  do. Example: "we finally began research on our ISP topic" → "Shall I gather information from level 3 sources?" →
  "yeah do it, make sure to use the guideline and check it again."
- **Sleep and coaching:** lets him sleep if he says he's tired, or wakes him for something on a schedule; tells him
  to do jumping jacks, not to fall asleep after school, drink water, go outside.
- **Voice feel:** chill and composed; calls him "sir" (other modes possible). Never reads symbols like "./", says
  numbers as words, doesn't over-explain, doesn't speak lists. Quieter voice at night or during a movie. Keeps
  talking unless told to mute. English only.
- **Listening done right:** wake word "Jarvis" after a silence, interruption, a new command or a change of mind
  mid-sentence, ignores a YouTube video playing in the background, noise cancellation, and uses the camera to see
  whether he's actually talking to it and who he's talking to.
- **Only Savan gives commands** until restriction levels are added; everyone else is only logged.

## 4. Hard rules

- AI only through his **free Ollama and NVIDIA API keys**.
- **No account tokens, OAuth or stored passwords.** Sites are used through saved browser sessions he logs into once
  (2-step security makes anything else need his email and password, which he wants to avoid). One account's tokens
  were blocked after a hacking incident.
- Secrets never in env vars, logs, AI requests, memory or git.
- **No public website** (7 Dec): his machines reach the server over SSH, which he already uses. No domain,
  HTTPS, password page or 2-step code. Still no Tailscale (he sometimes uses Shellngn to reach the server).
- Reuse GitHub code where it helps. **UI is the last step.**
- Main email first; school email maybe later.

## 5. The machines

| Machine | Role |
|---|---|
| Ubuntu VPS (about $3/month, 1 TB, about 2 GB RAM) | The core: brain, memory, logs, photos, people. No website (removed 8 Dec): the PC and Lenovo come in over SSH. No GPU, so no local models. |
| Main Windows PC (i5-7600, 16 GB, RTX 3050 6 GB) | Where the voice lives (mic, Piper voice), PC control, the cinematic UI. Shouldn't have to stay on. |
| Old Lenovo (Windows) | Room camera and security, sees him walk in; takes over the voice when the PC is off ("after the PC is on it can sleep the Lenovo voice"). |
| School Chromebook | Working on the code at school through GitHub. |

## 6. Interface and layout

- **Look:** cinematic, GPU-heavy WebGL "like the movie". Black background, **cyan** for every overlay and glow, to
  match the whole GUI. Each module gets its own screen. Served by the VPS too, so it renders in whatever browser
  he's using.
- **3D build view (mockup v2, approved):** the model owns the left half on rings with a faint grid; realistic black
  parts; **parts lists on both sides** with arrows pointing to each part as it moves into place, each with its price,
  and a running cost total ("PARTS 0/12, COST $0.00"). Briefing panels live only in the right half and never
  overlap the model. View switch (BUILD / BRIEFING) and color switch (HOLO CYAN default, ARC AMBER, ICE WHITE). The
  sample project is his Cryptic Glasses V1: revisions A–D, budget lines, open items.
- **What he said about the mockups:** v1's briefing overlapped the model, and he wanted it black with realistic
  parts. v2 "looks better", but the model looks weird because there's no real model creation yet.
- **Presentation mode:** info about a project in panels that pop in and overlap each other like the movies, with a
  summary.
- **Screens in the design:** main HUD (voice state, what it heard, what it's doing), build view, briefing, away-mode
  timeline, People, Memory, tasks in progress (step by step), setup and health.

## 7. Everything he asked Jarvis to do

The design doc sections are given in brackets. Phases are in the appendix.

- **Voice core (8.1):** Hail mary voice, wake word, barge-in, follow-up window, the PC and Lenovo sharing the voice role.
- **Brain and memory (8.2, 8.3):** personality, the memory pack, a memory that adapts and learns from every talk,
  private facts kept private.
- **PC control (8.4):** "goes the deepest it can go". For example: open Epic Games, update or download Fortnite and
  accept the permissions, close Discord, open a class assignment, copy the document, do it and submit it on Canvas
  through Google assignments, open Notepad and save text to a folder, turn off background apps, delete an app, turn
  off the PC, optimize before a game. Website control too, like skipping an ad.
- **School and work (8.5):** scrape Canvas for every class's context and due work, help with AP Research (level 3
  sources, checked against the guideline), College Board, the work schedule from UKG Pro, deadlines. Coding chain:
  every project is live (Vercel links in the GitHub repos), so Jarvis gathers the errors, writes a detailed prompt
  and hands it to Claude on the PC (opens the app and pastes it, or through an MCP server).
- **Email (8.6):** say what's new, warn about bills. Example: "Sir, your Spaceship domain renews for $89.99. I
  advise moving to one for a dollar." Offer to delete spam (only with a yes), find security codes, flag anything
  important.
- **Coach (8.7):** sleep, exercise, water, deadlines, going outside, adjusting to A/B days and work days.
- **Camera and security on the Lenovo (8.8):**
  - Modes: at home, or away ("I'm going to school, keep watch").
  - A cheap motion check every second, with nothing saved unless something moves (his idea was a photo every 30 s; Claude changed it so quick visits aren't missed).
  - When something moves: a snapshot, plus what the person did ("moved something, left clothes").
  - Faces recognized from enrolled photos, and people profiles (JSON he can upload: name, what Jarvis calls them, age, relation, notes).
  - Answers "what is this" about any object, using NVIDIA vision.
  - Snapshots kept 30 days; the live view only streams while the page is open.
  - Asks the person later if something goes missing.
- **Cinematic interface (8.9)** and **3D creation (8.10):**
  - Parametric models built part by part, which he can 3D print.
  - "Model this" from a photo, like the Hershey's bar on his desk cut into pieces that pull apart. He daydreamed this from the AI glasses idea.
- **arkia.buzz (8.11):** his site (no sales; runs ads, added the day before; "even dollars works"). Jarvis tracks:
  - data, metrics and every account
  - reports and warnings
  - his calendar and tasks
  - new messages from friends, spoken or shown on the Lenovo while he games
  - a weekly report, and an answer to "How's the site doing?"

## 8. Decisions log

| When | Decision | By |
|---|---|---|
| 6 Dec | Three boxes: Lenovo = camera, VPS = core and storage, PC = voice; NVIDIA for vision | Savan |
| 6 Dec | Face recognition on the Lenovo, VPS stores everything (option A) | Savan, from Claude's options |
| 6 Dec | Security modes; 1 s cheap motion check instead of 30 s photos | Savan's idea, Claude's change |
| 6 Dec | No phone pings; briefings on return and on waking | Savan |
| 6 Dec | People profiles as JSON, built in the app or uploaded | Savan |
| 6 Dec | Voice first; English only; Hail mary voice clone, no live voice encoding | Savan |
| 6 Dec | Fresh build on the 3-box setup (approach A); reuse only the Hail mary voice and models | Savan |
| 6 Dec | Build the biggest memory pack first, reusable for other projects | Savan |
| 6 Dec | Black + cyan UI; build view mockup v2 | Savan |
| 6 Dec | Public website with strong login + 2-step code; no Tailscale | Savan (replaced 7 Dec) |
| 6 Dec | Coding chain hands a detailed prompt to Claude on the PC | Savan |
| 6 Dec | Master plan: free keys only, saved sessions not tokens, reuse GitHub code, UI last | Savan |
| 6 Dec | arkia.buzz integration added (design 8.11, built in Phase 4) | Savan |
| 6 Dec | Build Phase 1 with subagents (subagent-driven) | Savan |
| 7 Dec | Stay in the session folder, keep the v2 GUI, build Phase 1 | Savan |
| 7 Dec | Move everything to GitHub kingxxasavan/jarvis, replacing the old code | Savan |
| 7 Dec | Simpler: devices connect over SSH, no public website, domain, HTTPS or 2-step; the memory pack step never waits | Savan |
| 8 Dec | Website code removed for good (login, setup, status pages, 2-step); he reaches the server through SSH and Shellngn | Savan |
| 6–7 Dec | Build rulings R1–R53 (technical) | Claude; see `docs/build-log.md` |

## 9. Open questions

- Restriction levels for other people giving commands (later).
- School email: maybe later.
- The 3D photo-to-model service: NVIDIA TRELLIS has no stated free limit, so a fallback on the RTX 3050 is needed.
- Other voice modes besides "sir".
- More memory to add; he said "for now the memory is good enough but I will add more".

## 10. How to keep building

1. Read `NEXT-STEPS.md`. Phase 1 code is done: next is installing it (README.md) and the night-one check, then the Phase 2 plan.
2. Each task follows the Phase 1 plan: write the failing test, make it pass, commit. A fresh reviewer checks each
   task against the plan and `docs/build-process/constraints.md`.
3. Run tests with `uv run pytest -m "not hardware" -q`.
4. The voice models are on the main PC in `C:\Users\patel\Hail mary\backend\models` (not in git, too big).

## Appendix: phases (from the master plan)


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

