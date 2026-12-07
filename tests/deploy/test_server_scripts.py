"""server/: the installer's testable pieces (lib.sh run with bash) and its layout."""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
LIB = ROOT / "server" / "lib.sh"
PACK = "memory/memory-pack/pack.json"


def lib(*cmd: str) -> subprocess.CompletedProcess:
    script = 'source "$1"; shift; "$@"'
    return subprocess.run(["bash", "-c", script, "lib", str(LIB), *cmd],
                          capture_output=True, text=True)


def touch(path: Path, text: str = "x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def dirs(tmp_path):
    src, app = tmp_path / "clone", tmp_path / "opt"
    touch(src / "core/jarvis_core/app.py", "new code")
    touch(src / "memory/build_pack.py")
    return src, app


def test_sync_keeps_server_only_files(dirs):
    src, app = dirs
    touch(app / "core/jarvis_core/app.py", "older code")
    touch(app / "core/jarvis_core/gone.py")
    touch(app / "secrets.toml")
    touch(app / "data/memory.sqlite")
    touch(app / PACK)
    touch(app / "memory/savan-memory.md")
    assert lib("sync_code", str(src), str(app)).returncode == 0
    assert (app / "core/jarvis_core/app.py").read_text() == "new code"
    assert not (app / "core/jarvis_core/gone.py").exists()
    for kept in ("secrets.toml", "data/memory.sqlite", PACK, "memory/savan-memory.md"):
        assert (app / kept).exists(), kept


def test_pack_state(dirs):
    src, app = dirs
    assert lib("pack_state", str(src), str(app)).stdout.strip() == "missing"
    touch(app / PACK)
    assert lib("pack_state", str(src), str(app)).stdout.strip() == "server"
    touch(src / PACK)
    assert lib("pack_state", str(src), str(app)).stdout.strip() == "clone"
    assert lib("pack_state", str(app), str(app)).stdout.strip() == "clone"


def test_copy_pack(dirs):
    src, app = dirs
    touch(src / PACK, "new pack")
    touch(app / "memory/memory-pack/old.md")
    assert lib("copy_pack", str(src), str(app)).returncode == 0
    assert (app / PACK).read_text() == "new pack"
    assert not (app / "memory/memory-pack/old.md").exists()
    assert lib("copy_pack", str(app), str(app)).returncode == 0  # running from /opt/jarvis itself
    assert (app / PACK).read_text() == "new pack"


def test_saved_domain(tmp_path):
    caddy = tmp_path / "jarvis.caddy"
    caddy.write_text("# Jarvis behind Caddy\n\njarvis.example.com {\n\tencode gzip\n}\n")
    assert lib("saved_domain", str(caddy)).stdout.strip() == "jarvis.example.com"
    assert lib("saved_domain", str(tmp_path / "none")).stdout.strip() == ""


def test_valid_domain():
    assert lib("valid_domain", "jarvis.example.com").returncode == 0
    for bad in ("bad domain", "-x.com", "localhost", "", "x.com/evil"):
        assert lib("valid_domain", bad).returncode != 0, bad


def test_scp_hint():
    out = lib("scp_hint", "/home/ubuntu/jarvis", "ubuntu", "jarvis.example.com").stdout.strip()
    assert out == "scp -r memory-pack ubuntu@jarvis.example.com:/home/ubuntu/jarvis/memory/"


def test_install_runs_terminal_setup_only_on_a_terminal():
    script = (ROOT / "server/install.sh").read_text()
    assert script.count("jarvis_core.setup_cli") == 1
    block = re.search(r"if \[ -t 0 \]; then\n(?:(?!\nfi\n).)*?jarvis_core\.setup_cli", script, re.S)
    assert block, "setup_cli must sit inside an `if [ -t 0 ]` block"
    assert "server/pair.sh" in script  # the fallback without a terminal


def test_paths_moved():
    for old in ("vps-install.sh", "pair.sh", "Caddyfile", "jarvis-core.service"):
        assert not (ROOT / "deploy" / old).exists(), old
    for new in ("install.sh", "lib.sh", "pair.sh", "Caddyfile", "jarvis-core.service"):
        assert (ROOT / "server" / new).exists(), new
    install = (ROOT / "server/install.sh").read_text()
    assert '"$APP/server/jarvis-core.service"' in install and '"$APP/server/Caddyfile"' in install
    assert "deploy/" not in (ROOT / "server/pair.sh").read_text()
    pc = (ROOT / "deploy/install-pc.ps1").read_text(encoding="ascii")
    assert "server/pair.sh" in pc and "deploy/pair.sh" not in pc


@pytest.mark.skipif(shutil.which("shellcheck") is None, reason="shellcheck not installed")
def test_server_scripts_pass_shellcheck():
    files = [str(p) for p in sorted((ROOT / "server").glob("*.sh"))]
    out = subprocess.run(["shellcheck", "-x", *files], capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0, out.stdout
