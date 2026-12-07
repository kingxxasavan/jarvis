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
