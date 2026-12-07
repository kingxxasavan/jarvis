# Savan's memory pack

Everything an AI needs to know Savan from day one. It's built for Jarvis, but any project or AI can load it.

| File | What it is |
|---|---|
| `NN-*.md` | One file per topic: identity, people, school, routine, work, accounts, machines, projects, how to talk to him, his room, taste, goals, rules, gaps, private. Readable by people and AIs. |
| `pack.json` | Every fact as a list, with a confidence tag, source, a "to confirm" flag and a private flag. For code. |
| `people.json` | One profile per person (family and friends), in the format the camera module uses for face enrolment. |

**Tags:**
- confidence: `high` (Savan said it directly and recently), `mid` (said before, may have changed), `low` (old
  or inferred)
- source: `chat-dec26` (the 6 Dec 2026 interview), `archive` (about_me.pdf, Oct 2026), `disk` (his project
  folders)

**Private facts** (`"private": true`) are money, health and personal history. Savan chose to keep them, under
three rules:
- they're never in an always-on prompt, only pulled in when a conversation needs them
- they're never shown to anyone else
- they're never spoken with other people in the room

**Never in this pack:** passwords, API keys, security codes.

**Editing:** change `../savan-memory.md` (the master), then run `python ../build_pack.py` to rebuild these files.
`people.json` is edited by hand.
