"""Deploy files: things that only go wrong on his machines, checked as text here."""
from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_agent_logs_are_never_committed():
    out = subprocess.run(["git", "check-ignore", "-q", "logs/agent.log"], cwd=ROOT)
    assert out.returncode == 0


def test_pc_installer_stops_the_running_agent_before_replacing_its_files():
    # Windows locks the .venv files a running agent has open, so a re-run's uv sync fails.
    script = (ROOT / "deploy" / "install-pc.ps1").read_text(encoding="ascii")
    stop = script.find('Stop-ScheduledTask -TaskName "Jarvis Agent"')
    sync = script.find("sync --package jarvis-agent")
    assert stop != -1 and sync != -1
    assert stop < sync


def test_personal_memory_is_not_in_git():
    # The repo is public so the server can clone it without a login; the pack is copied over by scp.
    tracked = subprocess.run(["git", "ls-files", "memory/memory-pack", "memory/savan-memory.md"],
                             cwd=ROOT, capture_output=True, text=True).stdout
    assert tracked == ""
    for path in ("memory/memory-pack/pack.json", "memory/savan-memory.md"):
        assert subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT).returncode == 0, path
