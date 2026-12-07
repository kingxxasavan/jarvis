# Jarvis (third build): Design

Date: 2026-12-06. Status: approved by the owner on 2026-12-06 ("get to building the master plan").

## 1. Intent

Jarvis is the owner's personal butler: a voice assistant with full control of his PC, his email, his school
and work, and a camera in his room. The owner has ADHD and a bad memory. He wants a Jarvis that "understands
my next move before I have to say it": he notices habits, keeps track of deadlines, gets him moving, and does
the work when asked.

Two earlier builds exist and both stalled: `C:\Users\patel\Hail mary` (Nov 2026) and `C:\Users\patel\Jarvis`
(Nov 2026). The owner builds late at night. When a build isn't useful the same night, he never comes back to
it. That is the main lesson, and it drives this design:

- **This is the complete build.** All modules below are in scope. Afterwards, only bugs, errors, checks and
  new features remain.
- **It must work when it's done, with no "finish it later" steps.** One command installs and starts each
  machine. Every key and login is asked for once, at first start, on one setup screen. When something
  breaks, Jarvis says out loud what broke and how to fix it.
- **The look matters a lot.** It must be cinematic and movie-like, and it may push the GPU hard.

## 2. The machines

| Machine | Role |
|---|---|
| **Ubuntu VPS** (~$3/month, 1 TB disk) | The brain and the memory. Runs the agent loop, stores everything, hosts the interface behind a login, and calls the AI providers. Reachable from anywhere. No GPU. |
| **Main PC** (Windows 11, i5-7600, 16 GB RAM, RTX 3050 6 GB) | Jarvis's voice, ears and hands while it is on. Mic, speakers, the cinematic interface and full PC control. Can be off or asleep. |
| **Old Lenovo laptop** (Windows) | Sits in the bedroom and is always on. It is the camera (faces, motion, away mode). While the PC is off or asleep it is also Jarvis's voice and ears. |

AI providers: the owner's **Ollama API key** (Ollama cloud models) and a **free NVIDIA API key**
(build.nvidia.com: chat models, vision models, and TRELLIS for image-to-3D). Neither the VPS nor the Lenovo
runs large models.

Language: **English only.**

## 2b. Access rules (owner's decision, 2026-12-06)

- **Free API keys only:** the Ollama key and the free NVIDIA key. No paid APIs.
- **No API tokens, OAuth apps or stored passwords for any account.**
  - Every account (Canvas, Infinite Campus, Google Docs, Drive, Gmail, Google Assignments, AP Classroom, UKG
    Pro, GitHub on the web, Vercel) is reached through a **saved, logged-in browser session**.
  - The owner logs in **himself, once**, in Jarvis's dedicated browser profile, including any two-step
    verification. Jarvis reuses that session afterwards.
  - Jarvis never asks for, types or stores an email address or password.
  - When a session expires, Jarvis says so and opens the login page for the owner. That is the only "later"
    step that is allowed, because two-step logins can't be avoided.
- **Git and GitHub from the PC** use the owner's existing local git and Claude Code setup. No new tokens.
- **Reuse proven code:** open-source GitHub projects and the owner's earlier builds are used wherever they save
  work, with licences checked before code is copied.
- **The cinematic interface is the last build step.** Everything before it works by voice and through a plain
  status page.

## 3. Goals

1. **Voice core that doesn't miss.** "Jarvis" wakes it every time. Once a conversation is going, no wake word
   is needed. It ignores YouTube and other people. You can interrupt it, give it a new command mid-reply, or
   change your mind mid-reply.
2. **One Jarvis across two speakers.** The Lenovo talks when the PC is off. The PC takes over when it turns on.
   It's one conversation with one memory.
3. **A personality that anticipates.** Brief, sharp, butler-like. He doesn't chat back about filler ("boring").
   He hears what you're doing and offers the next useful step.
4. **Memory that knows you from day one and adapts.** It is loaded with the owner's life up front and learns
   habits and patterns over time.
5. **Full PC control.** Apps, installs, updates, uninstalls, settings, game mode, websites, shutdown.
6. **School and work.** Canvas, Google Docs/Drive/Assignments, GitHub, research, coding, all checked against
   the guideline.
7. **Email.** Watches Gmail, warns about bills with advice, cleans up spam, reads out security codes, and
   surfaces anything important.
8. **Coach.** Sleep after school, wake-ups tied to deadlines, Iron Man-style briefings, exercise nudges.
9. **Camera and security.** Recognizes people, logs arrivals, runs an away mode with a "what happened while you
   were gone" timeline, and answers "where's my ___?".
10. **Cinematic interface.** Black with cyan. A 3D build view and a briefing view, as in the approved mockup.
11. **3D creation.** Turns an idea into a parametric model with an animated assembly, part lists and prices.
    Turns a photo into a 3D model that can be cut into pieces.

## 4. Non-goals

- Languages other than English.
- Phone push notifications (the owner chose briefings over pings).
- Running large models on the VPS or the Lenovo.
- Anything from the earlier builds except the voice and the lessons (see section 6).
- Commercial or shared use. This is one person's assistant.

## 5. Anti-goals (failure even if it technically works)

- **It misses "Jarvis"**, or needs a couple of tries. This is the main thing that killed Hail mary.
- **It answers YouTube**, the TV, or someone else in the room.
- **It needs a "later" step to be useful**: a manual config file, a half-wired module, a setting the owner
  has to remember.
- **Two Jarvises answer at once** (the PC and the Lenovo).
- **A yes-first action runs without a yes** (section 8.4). This matters more than usual because it listens
  out loud, so a video saying "delete that" must never delete anything.
- **Someone other than the owner controls the PC** through the internet-facing VPS.
- **Security codes, API keys or passwords** reach the AI providers, the logs or memory.
- **It reports success when something failed**, or fails silently.
- **It looks flat or generic.**

## 6. Approaches considered

- **A. Fresh build on the new three-machine setup, reusing Hail mary's best parts. (Chosen by the owner.)**
  Built around VPS brain + PC + Lenovo from the first line. Takes over the Hail mary Jarvis voice
  (`backend/models/jarvis-high.onnx` + `.json`, a Piper voice that runs fine on CPU) and its speech-detection
  models (`silero_vad.onnx`, `smart-turn-v3.2-cpu.onnx`). Listening is rebuilt from scratch.
- **B. Upgrade Hail mary.** Move its brain and memory to the VPS and add the Lenovo. A lot already exists, but
  it was built for "everything on one PC plus Supabase," and it carries the listening design that kept
  missing the owner. Rewiring a large unfinished codebase costs more than starting clean. Rejected.
- **C. Glue ready-made tools together** (a stock voice assistant, a PC-control agent, email automation).
  Quickest to talk, but it would look and feel like three stock apps, fight the cinematic interface, and
  need babysitting. Rejected.

Why Hail mary missed the wake word: its `attention.py` found "Jarvis" by fuzzy-matching the **speech-to-text
transcript**. A missed or misspelled transcription meant a missed wake. The second build (`C:\Users\patel\Jarvis`)
used a dedicated detector (Porcupine's built-in "jarvis"), and its hearing code (voiceprints with calibrated
thresholds, echo cancellation) may be mined for ideas or code.

## 7. How the pieces connect

- **The PC and the Lenovo always connect out to the VPS** over an encrypted, authenticated connection. The VPS
  never reaches into the house, so no ports are opened at home.
- **The VPS is the single brain.** Every utterance from either device goes into one shared conversation and one
  memory. Tools that act on a machine (PC control, camera, speaker) are run by the agent on that machine, at
  the VPS brain's request.
- **Who talks:**
  - PC off or asleep: the Lenovo listens and speaks.
  - PC on: the PC listens and speaks, and the Lenovo's mic and speaker go quiet. The Lenovo's camera keeps
    working.
  - PC goes off or to sleep: the Lenovo takes over automatically.
  - Only one device has the mic at a time, and the VPS decides which.
- **The voice:**
  - PC and Lenovo: the Hail mary Jarvis voice, run live on each.
  - Reaching Jarvis remotely through the VPS (from a browser elsewhere): text, or a plain built-in voice. The VPS
    never runs the cloned voice.
- **Remote access (owner's choice): a public website, no app to install.** The owner uses web tools like
  Shellngn and wants Jarvis reachable from any browser, including school computers. The VPS can trigger full
  PC control, so the login is the only barrier and must be strong:
  - HTTPS on one of the owner's domains
  - a password plus two-factor (an authenticator app or passkey)
  - lockout and rate limiting after failed tries
  - sessions that expire
  - a fresh two-factor check before any yes-first action (8.4) is approved remotely

  The PC and Lenovo agents never accept connections themselves. They only take orders over their own outbound
  link to the VPS.

## 8. Modules

### 8.1 Voice core

**Starting a conversation**
- **A dedicated wake-word detector** runs constantly and does only that job. It is not transcript matching.
- **Conversation mode.** After the wake word, or while Jarvis is briefing or in a back-and-forth, no wake word
  is needed as long as the system is confident the owner is speaking to it. After a stretch of silence it goes
  back to needing "Jarvis."

**Knowing it's the owner, talking to Jarvis**
- **Voiceprint.** It learns the owner's voice and ignores other voices.
- **Camera.** Is the owner's mouth moving, and is he facing the camera? If someone on YouTube talks and his
  lips aren't moving, it isn't him. Uses the Lenovo camera (and a PC webcam if one is present).
- **System-audio cancellation.** The PC subtracts its own output, including its own voice and anything
  playing (YouTube, games), from the mic signal, using what Windows is playing as the reference. Audio from
  other devices (a phone, a TV) is handled by the voiceprint and camera checks.
- **Noise suppression** for fans, AC and street noise.

**While it talks**
- **Barge-in:** the owner starts talking and Jarvis stops.
- **New command mid-reply** replaces the old one.
- **Changing your mind mid-task** ("actually make it shorter," "skip the emails") adjusts the work in progress.

**Speech-to-text:** the PC uses its GPU. The Lenovo needs something that runs on an old CPU. The builder
picks the engine (section 11), with the latency target below.

**Latency target (my call):** Jarvis starts speaking within about 1.5 s of the owner finishing a short request
on the PC. Longer work is acknowledged at once ("On it, sir") and reported when done.

### 8.2 Brain and personality

- **The agent loop runs on the VPS** with tool calling. Ollama cloud is the main model provider and NVIDIA the
  second provider and the vision provider.
  - Model IDs come from config and are checked against the models each key actually serves at startup.
    Nothing is hard-coded or guessed.
  - Hail mary used `gemma4:31b` and `gpt-oss:120b` on Ollama cloud and Nemotron on NVIDIA. Those are starting
    candidates, not requirements.
- **Personality:** a dry, efficient British butler. He calls the owner "sir," but not in every sentence.
  - **Short by default.** He does not reply to filler ("you know, boring") with chit-chat. He listens for what
    the owner is about to do and offers the next useful step: "Shall I gather research from level 3 sources
    for the ISP?"
  - **Anticipates** using memory (8.3): schedule, deadlines, habits.
    - **Checks his own work** against the relevant guideline or rubric before calling it done, and says what he
    checked.
  - **Speaks like a person** (owner's pet peeves). Spoken replies are written for the ear:
    - numbers said the way a person would say them
    - no symbols, paths, code or links read aloud
    - no spoken lists
    - no over-explaining

    Tone: chill and composed.
  - **Nicknames:** "sir" by default. If Jarvis hears someone give the owner a nickname, he can use it to tease
    him. Personality settings can switch styles.

### 8.3 Memory

**The memory pack (step 0).** The owner wants the most detailed memory pack he has ever made, **reusable by
other projects**. So it's a portable folder: plain Markdown with tagged facts plus a machine-readable JSON. It
is not tied to Jarvis's database. Jarvis imports it on first start and can export his learned memory back into
the same format.

**Pre-loaded knowledge (day one)**
- The owner himself: `C:\Users\patel\Hail mary\about_me.pdf` and his profile JSON (8.8).
- His people: the family profiles (8.8).
- His stuff: Canvas courses and assignments, Google Docs and Drive, GitHub repos, and project folders such as
  `C:\Users\patel\Downloads\Cryptic Glasses V1`. These are indexed up front, so "the ISP" or "the glasses"
  already mean something.

**Adaptive memory**
- **Facts** learned from conversation, updated when they change, and retired when they stop being true.
- **Routines and patterns:**
  - when he gets home
  - that he tends to sleep after school
  - that he works on weekdays
  - which games he plays and when
  - that he doesn't exercise
  - which kinds of deadlines he tends to miss

  Jarvis uses these to act before being asked: nudges, wake-ups, offering the next step.
- **Episodes:** what happened and when, so he can answer "what did I say about X last week?" or "where did I
  put my charger?" (the camera sightings in 8.8 feed this).
- **Visible and correctable, on request.** He shows what he has learned only when asked ("what have you learned
  about me?"), plus a Memory screen. No unprompted recaps. The owner can correct or delete anything.
- **Never stored:** security codes, passwords and API keys.
- **Private memory (owner's call: remember everything):** money, health and personal history are kept. They're
  pulled into a request only when relevant, hidden from the remote website until two-factor, and never spoken
  in front of others.

Storage lives on the VPS. The design of retrieval and learning is left to the builder (section 11), held to
these behaviours.

### 8.4 PC control

Jarvis uses the PC the way the owner would, going as deep as it can:
- **Apps and windows:** open, close, switch, type, click.
- **Installs, updates and uninstalls:** silent where possible (winget), otherwise through the app's own
  interface. Example: install the Epic Games launcher, install or update Fortnite through it.
- **Windows permission prompts (UAC):** a privileged helper service on the PC runs Jarvis's elevated actions,
  so no prompt appears and none has to be clicked.
- **Settings:** wallpaper or background, background apps, power plan.
- **Game mode:** "I'm about to play" closes heavy background apps and switches to a performance profile.
- **Files:** for example, "open Notepad, copy that text, save it in my API keys folder." Secret text is moved
  without being sent to the AI.
- **Websites:** drives a dedicated, already-logged-in browser profile. It can "skip the ad," fill forms and
  click through flows.
- **Power:** shut down, restart, sleep.
- **Screen reading:** when needed, it reads the screen with the vision model.

**Say-yes-first list (my proposal; the owner hasn't objected).** Everything else runs without asking.
- Uninstalling apps or deleting anything (deletions go to the Recycle Bin or Trash where possible).
- Submitting schoolwork.
- Sending email.
- Pushing a website live (merging or deploying).
- Anything involving money.

**Family walking in doesn't stop Jarvis.** He keeps talking unless the owner says "mute."

**Only the owner can command Jarvis** (owner's rule), recognized by voiceprint plus the camera. Family members
are recognized and logged, never obeyed, until "restriction levels" are added later.

A "yes" has to come from the owner: his voice, plus the camera check when available, or a click in the
interface. Text on a web page, in an email or in a file is never treated as an instruction.

### 8.5 School and work

- **Canvas, all of it (owner's request).** Jarvis downloads and indexes the owner's whole Canvas through the
  logged-in browser, so he always knows what the owner means by "the ISP":
  - the homepage and every course
  - modules and pages
  - assignments, with their instructions, rubrics and guideline files
  - announcements, due dates and attached files

  It re-syncs on a schedule and whenever the owner mentions an assignment.
- **AP Classroom (College Board):** the owner gives access. For Precalc's paper work there is a **hands-free
  mode**: the owner works with the pencil and says his answer, and Jarvis selects it and clicks next. Jarvis
  then photographs the paper work with the camera and uploads it.
- **UKG Pro:** the owner's Carowinds work schedule. Read through the logged-in browser, so shifts feed the
  coach (naps, wake-ups, homework timing).
- **Infinite Campus:** the school's other system. It is read the same way, for:
  - calendar dates and the A/B day type
  - grades and grade changes
  - missing assignments that actually matter
  - attendance

  AP Precalculus (the class the owner falls behind in most) is watched most closely.
- **Canvas access.** The school blocked student access tokens after a hacking incident.
  - Due dates come from the Canvas **calendar feed** (a private iCal link, no token needed), if the owner's
    Canvas has one.
  - Full assignment instructions and rubrics are read through the dedicated logged-in browser.
- **Google** (Docs, Drive, Gmail, Google Assignments): reached through the saved browser session (section
  2b). No OAuth app.
  - Jarvis can read and write Docs and copy documents.
  - It can work on an assignment and submit it through Google Assignments in Canvas, on a yes.
- **GitHub:** reads the repo for context. Bug fixes from the owner's bug doc go onto a branch, and Jarvis says
  "ready to ship" and waits for a yes before merging or deploying.
- **Research:** gathers sources at the level the assignment's guideline requires (for example "level 3
  sources"), cites them, and checks the result against the guideline before reporting.
- **Coding: the chain (owner's design).**
  1. Jarvis gathers every error: the live site, logs, the bug doc, the repo.
  2. He writes one detailed prompt.
  3. He hands it to **Claude on the PC**. In order of preference (my call): Claude Code's command line, run
     headless in the repo, which is the most reliable; an MCP server; or opening the Claude desktop app and
     pasting.
  4. Jarvis verifies the result himself (tests, the live site) before saying it's done.

  Every project is live somewhere. Jarvis finds each one's Vercel link from its GitHub repo, and works out
  from context which site a bug doc belongs to. Vercel access may come later. Small edits can still use an
  Ollama cloud coding model.
- **Academic honesty (heads-up given to the owner):** many schools treat AI-written, AI-submitted work as
  cheating. Submitting stays on the yes-first list, so the owner always sees it first.
- **Everything in progress** shows step by step in the cinematic interface.

### 8.6 Email (Gmail; a school account may be added later)

- **Watches for new mail** and sorts it: important, bill or renewal, security code, spam or junk.
- **Bills and renewals:**
  - warns with the amount and date
  - gives advice, such as moving a domain whose renewal is $89.99
  - any suggested alternative is checked live (real availability, real price) before it is suggested
- **Spam cleanup:** offers to clear it and moves it to Trash on a yes.
- **Security codes:** extracted on the machine, read out ("Your Discord code is 482-913"), never sent to the
  AI and never stored.
- **Important mail** goes into the briefings. Replies are written in the owner's style and sent on a yes.

### 8.7 Coach

- **After school:** if the owner says he's tired, Jarvis checks deadlines and the schedule.
  - Nothing urgent: he lets him sleep.
  - Something is due: he says how long he can sleep ("You can have 40 minutes, sir. The essay is due at 11.")
    and wakes him in time.
  - The Lenovo speaks the wake-up, so it works with the PC off. It keeps going until he is up, confirmed by
    voice or the camera.
- **Morning briefing, every school day (A or B):** the time, the weather, today's classes from the A/B
  schedule, and anything important (a test, a paper his parents need to sign). He also allows for the extra
  five minutes to get out of the student lot after school.
- **Life admin:** car upkeep (2019 Nissan Rogue: an oil change is due now), the senior-portrait date with a
  haircut reminder before it, and Hindu festival dates. These come up in briefings at the right time.
- **Focus music:** the Horimiya soundtrack helps the owner focus. Jarvis can put it on when it's time to work.
- **Wake-up briefing (Iron Man style):** time, what's due and roughly how long each item takes, anything the
  camera saw, important email. Then: "What's first?"
- **Exercise:** gentle reminders by default. He steps it up when the owner is bored or feeling down. He notices
  long stretches without moving and suggests jumping jacks or similar, and adapts to what works.
- **Ignored wake-ups and nudges get louder** (owner's call, for now).
- **Quiet hours:** at night and during movies, Jarvis speaks low so his voice doesn't carry through walls.
- **Do not disturb while gaming or on a Discord call:** only finished projects and truly important things get
  through, shown silently on the **Lenovo's screen**, never spoken over the call.
- **3 am wind-down:** if the owner doesn't want to get up, Jarvis shuts the PC down. **Dinner check** if he
  hasn't eaten.
- **Autonomy:** the owner wants Jarvis as autonomous as possible. He acts without asking everywhere except the
  say-yes-first list.
- **Breaking the scroll:** the owner's pattern is to scroll TikTok until he thinks "I should do something."
  Jarvis offers **one concrete next thing** at the right moment (from deadlines and projects), not a lecture.
- **School priority (owner's attitude):** senior year, passing is what matters. Jarvis protects deadlines that
  count, especially AP Precalc's paper AP Classroom work and AP Research's daily work, and doesn't chase
  perfection. Python is low priority.
- **Deadlines:** he tracks them from Canvas and docs and warns early, especially for the kinds of work the
  owner tends to miss.
- **Tone:** helpful, not a nag. If something annoys the owner, Jarvis backs off and remembers that.

### 8.8 Camera and security (from the earlier approved vision design)

- **The PC and the Lenovo are in the same room** (owner confirmed). The Lenovo's camera is placed to see both
  the door and the owner at the PC, so the lip check (8.1) works at the desk. If the angle can't cover both, a
  cheap PC webcam is added.
- **Lenovo watches the room:**
  - recognizes enrolled faces on the laptop itself
  - sends only events plus snapshots to the VPS
  - the VPS stores them and asks the NVIDIA vision model what happened
- **Arrival:** recognizing the owner walking in triggers the greeting ("Good afternoon, sir. How was
  school?").
- **Normal mode:** recognizes faces, logs who comes in and when, answers "what is this?".
- **Away or security mode** switches on **automatically** when the owner leaves (owner's call), or by voice
  ("I'm going to school, keep watch"). Everyone who enters is logged, along with what they did:
  - a cheap motion check about once a second, which saves nothing and calls no AI
  - on movement: takes pictures, identifies who it is, and sends a before and after to the vision model, so
    it can say things like "Mom came in at 2:14 pm, moved the chair, put clothes on your bed"
  - frames with nothing happening are deleted
  - result: a timeline of what happened while he was gone, delivered in the "welcome back" briefing, for
    example "Your brother came in at 3:12 and took the keyboard and mouse."
- **Inventory (owner's idea):** the owner photographs every closet and drawer. The vision model lists what's in
  each, and Jarvis stores an inventory of where every piece of tech lives. A spoken "I put the HDMI cables in
  the second drawer" updates it.
- **"Where's my ___?":** the vision model notes objects in snapshots over time. Jarvis answers from the last
  sighting ("Your charger was on the desk at 4:10 pm").
- **Camera placement:** the desk is by a window. The Lenovo should face away from the window (window behind the
  camera), or backlight will hurt the face and lip checks.
- **Profiles JSON:** one per person, or a whole family list in one upload. Filled in on the People screen or
  uploaded.
  - Fields: name, what Jarvis calls them ("sir"/"Savan" for the owner), age, relation, photos, notes, plus any
    extra fields the owner adds.
- **Privacy defaults (earlier calls):** snapshots kept 30 days. Live view only streams while the page is open.

### 8.9 Cinematic interface

- **Look (approved):** black background with cyan for every overlay, glow and line. Movie-HUD style.
  - Reference mockup:
    `.superpowers/brainstorm/1808-1796538599/content/build-and-briefing-v2.html` in this session folder.
  - From the mockup: rings under the model, parts lists on both sides with arrows to each part and prices,
    a running cost total, and briefing panels that pop in and overlap each other but never cover the model.
- **Built with WebGL (three.js-class).** Runs as an app window on the PC. The same interface is served by the
  VPS behind the login for remote use.
- **Screens:**
  - main HUD: voice state, what it heard, what it's doing
  - build view
  - briefing
  - away-mode timeline
  - People
  - Memory
  - tasks in progress, with step-by-step view
  - setup and health

### 8.10 3D creation

- **Idea to model:** Jarvis writes parametric models (OpenSCAD, like the Cryptic Glasses files), one part per
  module.
  - Each part is rendered to STL, and the build view animates the real parts assembling.
  - Part lists show live-looked-up prices and a total.
  - The models are real files the owner can 3D print.
- **Photo to model:** "Jarvis, model this" takes a photo (Lenovo or PC camera) and sends it to TRELLIS on
  NVIDIA, which returns a 3D object.
  - Jarvis can cut it into pieces (for example the squares of a Hershey's bar) that can be pulled apart and
    rebuilt in the build view.
  - NVIDIA offers TRELLIS as a trial service with no stated free limit, so a fallback that runs on the RTX 3050
    is needed.
  - Fine detail (lettering) may come out soft from a single photo.
- **Project briefing:** "Where am I on the glasses?" brings up the briefing view, built from the project's
  files, memory and to-dos.

### 8.11 arkia.buzz (the owner's site; added 2026-12-06)

The owner wants his site wired in: data, metrics, all accounts, reports, warnings, his calendar, his tasks and
new messages from friends. His older JarvisVoice notes already treat arkia as the place his calendar events,
due items and friends' messages live (for example a Carowinds shift, a test, a meeting, "Message from Sam").

- **What Jarvis reads:**
  - Metrics: visits, sign-ups, ad earnings (ads went live 2026-12-05), sales once shop.arkia.buzz has any.
  - Accounts: the site's user accounts, new and active.
  - Reports and warnings: anything the site flags, plus failed deploys and runtime errors from its Vercel
    dashboard.
  - Calendar and tasks: merged with Canvas, Infinite Campus and UKG shifts into one "what's coming up" list.
  - Friends' messages: who wrote, and a short summary.
- **How (follows section 2b, no tokens):** a reader that scrapes the owner's own logged-in pages (arkia admin
  or dashboard, Vercel dashboard), from the saved browser session he logs into once. It checks every five
  minutes and reports only what changed.
  - If his site has no dashboard page that shows one of these things, the fix lives in his site's code (a
    simple owner-only page), which the coding chain can build; Jarvis does not ask for a database password.
- **Where it shows up:**
  - Morning and wake-up briefings: today's calendar and tasks, yesterday's numbers in one line ("Forty visits,
    about twelve cents from ads").
  - A friend's message: spoken right away ("Parneel messaged you on arkia, sir: are you on tonight?"), unless
    gaming, a Discord call or quiet hours; then it goes on the Lenovo screen.
  - A warning (site down, deploy failed, an error spike): spoken once, even in do-not-disturb, because it's
    important.
  - A weekly report on Sunday evening, only when asked or when something moved.
- **Asking:** "How's the site doing?", "Any messages?", "What's on my calendar this week?", "Add a task: …"
  (adding is done through the site's own page in the saved session, on the yes-first list until the owner
  says otherwise).

## 9. Setup, health and "ready to go"

- **One command per machine:** VPS (Ubuntu), PC (Windows), Lenovo (Windows).
  - The PC and Lenovo agents start with Windows.
  - Re-running the command repairs or updates.
- **First run opens one setup screen** that collects everything once:
  - Ollama and NVIDIA keys
    - opening each site in Jarvis's browser so the owner can log in once himself (Canvas, Campus, Google, AP
    Classroom, UKG Pro, GitHub, Vercel, arkia.buzz)
  - the Canvas calendar feed link
  - voice enrolment (the owner's voiceprint)
  - face photos and profiles
  - the VPS login
- **Health:** each module reports its own status. When something breaks, Jarvis says what and how to fix it,
  and the health screen shows the same.
- **Secrets:** stored only on the machine that needs them, never in logs, never sent to the AI.

## 10. Build order and definition of done

**Step 0, first (owner's request): the big memory file.** Before any code, build the pre-loaded knowledge:
a large, structured file of everything Jarvis should know about the owner, his people, school, work,
projects, routines, habits, preferences and goals. It is drafted from `about_me.pdf` and the project
folders, then filled in by interviewing the owner. Section 8.3's memory loads it on first start.

Then the modules, built one at a time. Each module is tested and working before the next starts, so a stop halfway still
leaves everything built so far working.

1. VPS brain, memory and setup. The PC agent with the voice core. The Lenovo voice handoff.
2. PC control.
3. School and work (Canvas, Google, GitHub, research, coding) and email.
4. Camera, security, "where's my stuff," arrival, coach.
5. 3D creation and photo-to-3D (shown in a plain viewer first).
6. **Last: the cinematic interface** (owner's call), over everything already working.

**Done** means every one of these real scenarios runs end to end on the real machines:
- Walking in after school: greeting, then the ISP research flow with a guideline check.
- "What's due?"
- "How's the site doing?" and a friend's arkia message read out (or shown on the Lenovo while gaming).
- Install Epic plus Fortnite. Close Discord. Game mode. Shut down.
- The bills, spam and security-code email flows.
- A nap with a deadline-aware wake-up and a briefing.
- A full away-mode day with the welcome-back timeline.
- "Where's my charger?"
- "Build me the glasses," with the assembly view.
- The Hershey's bar photo to 3D, cut into pieces.
- YouTube playing during all of it, without Jarvis answering it.

## 11. Decided by the owner vs. builder calls

**Decided by the owner:**
- Approach A.
- The three-machine roles.
- The PC is the voice. The Lenovo speaks while the PC is off.
- The Hail mary voice. English only.
- No pings, only briefings.
- The complete build in one go.
- Black with cyan, and the mockup v2 layout.
- Email does everything.
- The coach behaviour.
- The personality example.
- What memory must capture.
- Canvas without a token.
- Photo to 3D.
- PC and Lenovo in the same room.
- Remote access through a public website (no Tailscale), with strong login.
- Gmail as the main email. A school account maybe later.
- The big memory file comes first.

**My calls (the owner can overrule):**
- The say-yes-first list.
- Security codes and keys never reach the AI.
- Spam goes to Trash, not permanent deletion.
- The 1.5 s latency target.
- Remote access uses text or a plain voice.
- An Ollama cloud model for coding.
- The 30-day snapshot retention and live view only while the page is open.
- A privileged helper for UAC.
- A local fallback for photo-to-3D.
- The VPS stack stays lean. The owner says about 2 GB of RAM. The installer checks the real RAM and CPU and says if
  something won't fit.
- Speech-to-text on the Lenovo is local by default. The installer measures its speed. If the Lenovo is too
  slow, speech after the wake word (only that) goes to NVIDIA's hosted speech-to-text, and the setup screen
  says so.

**Left to the builder:**
- The wake-word engine.
- The speech-to-text engine on each machine.
- Noise suppression and the lip-activity method.
- The memory storage and retrieval design.
- The PC automation libraries.
- The web search and price-lookup source.
- The VPS stack (language, database, web server, TLS).
- The packaging of the PC interface window.
- The local photo-to-3D model.

All of these are held to the behaviours and anti-goals above.
