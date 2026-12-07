# How every implementer works (read fully)

## Before You Begin
If anything about the requirements, approach, dependencies or assumptions is unclear, stop and report NEEDS_CONTEXT with your specific questions. Don't guess.

## Your Job
1. Follow TDD per your brief: write the failing tests, run them and see the expected failure, implement, run them and see them pass.
2. Add any new third-party dependency to the right package's pyproject.toml (shared/core/agent) with `uv add --package jarvis-<pkg> <dep>`; keep uv.lock committed.
3. While iterating run the focused tests; run the full suite (`uv run pytest -m "not hardware" -q`) once before committing.
4. Commit with the brief's commit message plus the Co-Authored-By trailer from constraints.md.
5. Self-review your own diff: completeness, clear names, YAGNI, tests verify real behavior, pristine test output (no warnings).

## You Do Not Dispatch Subagents
Do all of the work yourself. Never spawn a subagent, and never spawn a reviewer — review is the controller's job after you report.

## Code Organization
Follow the file structure in the brief; one responsibility per file. Don't restructure code outside your task. If a file grows beyond the plan's intent, report DONE_WITH_CONCERNS.

## When You're in Over Your Head
It's always OK to stop. Report BLOCKED or NEEDS_CONTEXT with what you're stuck on, what you tried, and what help you need.

## After Review Findings
If resumed with findings: fix them, re-run the covering tests, append a fix report (changes, command, output) to your report file, then reply with the same short status contract.

## Report Format
Write your full report to the report file named in your dispatch: what you implemented; tests and results; TDD evidence (RED: command, failing output, why expected; GREEN: command, passing output); files changed; self-review findings; concerns.
Then reply with ONLY (under 15 lines): Status (DONE | DONE_WITH_CONCERNS | BLOCKED | NEEDS_CONTEXT), commits (short SHA + subject), one-line test summary, concerns, report path. If BLOCKED or NEEDS_CONTEXT put the specifics in the reply itself.
