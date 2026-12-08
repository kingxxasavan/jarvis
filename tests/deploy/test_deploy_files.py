"""Deploy files: things that only go wrong on his machines, checked as text here."""
from __future__ import annotations

import re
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
    # The repo is public so the server can clone it without a login; the PC installer sends the pack.
    tracked = subprocess.run(["git", "ls-files", "memory/memory-pack", "memory/savan-memory.md"],
                             cwd=ROOT, capture_output=True, text=True).stdout
    assert tracked == ""
    for path in ("memory/memory-pack/pack.json", "memory/savan-memory.md"):
        assert subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT).returncode == 0, path


def ps1() -> str:
    return (ROOT / "deploy" / "install-pc.ps1").read_text(encoding="ascii")


def test_pc_installer_links_through_the_ssh_tunnel():
    script = ps1()
    assert 'url = "ws://127.0.0.1:18765/ws/device"' in script and "wss://" not in script
    assert re.search(r"^\[tunnel\]\nhost = \"\$", script, re.M)  # agent.toml gets the server's address
    assert "/opt/jarvis/server/add-device.sh" in script
    assert "Paste the device key" not in script and "pair.sh" not in script  # no copy and paste


def test_pc_installer_makes_and_locks_the_ssh_key():
    script = ps1()
    # PowerShell 5.1 drops an empty "" argument to a program; Start-Process passes the line as written.
    assert "$KeygenExe = Get-Command ssh-keygen.exe" in script
    assert re.search(r"Start-Process -FilePath \$KeygenExe", script) and '-N ""' in script
    assert re.search(r"icacls \$SshKey /inheritance:r", script)  # Windows ssh refuses a key others can read
    assert "jarvis-memory-pack.zip" in script and "StrictHostKeyChecking=accept-new" in script


def test_pc_installer_ends_a_leftover_tunnel_before_the_update():
    # Stopping the task kills pythonw but not its ssh child, which would keep port 18765.
    script = ps1()
    kill = script.find("127.0.0.1:18765:")
    sync = script.find("sync --package jarvis-agent")
    assert kill != -1 and kill < sync


def test_ssh_key_is_never_committed():
    for path in ("agent.ssh_key", "agent.ssh_key.pub"):
        assert subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT).returncode == 0, path


def test_every_locked_package_downloads_on_windows():
    # uv locks for every platform but only checks downloads for the ones it's told to. The newest
    # nvidia-cublas-cu12 (12.9.3.13) shipped Linux files only, so the PC installer's uv sync failed.
    import tomllib

    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    missing = []
    for pkg in lock["package"]:
        if "sdist" in pkg or pkg.get("source", {}).get("registry") is None:
            continue  # builds anywhere, or it's one of ours
        names = [w["url"].rsplit("/", 1)[-1] for w in pkg.get("wheels", [])]
        if not any(n.endswith(("win_amd64.whl", "-none-any.whl")) for n in names):
            missing.append(f"{pkg['name']}=={pkg['version']}")
    assert missing == []


def test_lock_must_work_on_the_pc_and_the_server():
    import tomllib

    uv = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["uv"]
    envs = uv["required-environments"]
    assert "sys_platform == 'win32' and platform_machine == 'AMD64'" in envs
    assert "sys_platform == 'linux' and platform_machine == 'x86_64'" in envs
