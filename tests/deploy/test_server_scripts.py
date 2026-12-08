"""server/: the installer's testable pieces (lib.sh run with bash) and its layout."""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
LIB = ROOT / "server" / "lib.sh"
PACK = "memory/memory-pack/pack.json"

# These run the server scripts for real: they need Linux tools (rsync, useradd) and root.
linux_only = pytest.mark.skipif(sys.platform == "win32", reason="server script: needs Linux and root")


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


@linux_only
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


@linux_only
def test_copy_pack(dirs):
    src, app = dirs
    touch(src / PACK, "new pack")
    touch(app / "memory/memory-pack/old.md")
    assert lib("copy_pack", str(src), str(app)).returncode == 0
    assert (app / PACK).read_text() == "new pack"
    assert not (app / "memory/memory-pack/old.md").exists()
    assert lib("copy_pack", str(app), str(app)).returncode == 0  # running from /opt/jarvis itself
    assert (app / PACK).read_text() == "new pack"


KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOm1o3sIk3vXk0oV4c1cJjvJvJp1Qm0aZb5xYV0yq2Xx"


def test_clean_pubkey():
    out = lib("clean_pubkey", KEY + " savan@PC\r")
    assert out.returncode == 0 and out.stdout.strip() == KEY
    assert lib("clean_pubkey", "  " + KEY + "  ").stdout.strip() == KEY
    for bad in ("", "ssh-rsa AAAAB3NzaC1yc2E", KEY + " " + KEY,
                'command="sh" ' + KEY, "ssh-ed25519", KEY + " a b"):
        assert lib("clean_pubkey", bad).returncode != 0, bad


def test_tunnel_line():
    out = lib("tunnel_line", "pc", KEY).stdout.strip()
    assert out == 'restrict,port-forwarding,permitlisten="127.0.0.1:1",permitopen="127.0.0.1:8765" ' + KEY + " jarvis-pc"


@linux_only
def test_put_key_replaces_only_that_role(tmp_path):
    keys = tmp_path / "authorized_keys"
    keys.write_text("ssh-ed25519 OTHER someone@laptop\n")
    lib("put_key", str(keys), "pc", "line-pc-1 jarvis-pc")
    lib("put_key", str(keys), "lenovo", "line-len jarvis-lenovo")
    lib("put_key", str(keys), "pc", "line-pc-2 jarvis-pc")
    assert keys.read_text().splitlines() == [
        "ssh-ed25519 OTHER someone@laptop", "line-len jarvis-lenovo", "line-pc-2 jarvis-pc"]
    assert oct(keys.stat().st_mode & 0o777) == "0o600"


def pack_b64(tmp_path, names: dict[str, str], pax: dict[str, str] | None = None) -> str:
    import base64
    import io
    import tarfile

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz", format=tarfile.PAX_FORMAT) as tar:
        for name, text in names.items():
            data = text.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.pax_headers = pax or {}
            tar.addfile(info, io.BytesIO(data))
    return base64.b64encode(buf.getvalue()).decode() + "\r\n"


def unpack(app: Path, b64: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", "-c", 'source "$1"; unpack_pack "$2"', "lib", str(LIB), str(app)],
                          input=b64, capture_output=True, text=True)


def test_unpack_pack(tmp_path):
    app = tmp_path / "opt"
    touch(app / "memory/memory-pack/old.md")
    good = pack_b64(tmp_path, {"memory-pack/pack.json": "{}", "memory-pack/01-identity.md": "me"})
    assert unpack(app, good).returncode == 0
    assert (app / PACK).read_text() == "{}"
    assert not (app / "memory/memory-pack/old.md").exists()
    for bad in ({"memory-pack/pack.json": "{}", "../evil": "x"},
                {"memory-pack/pack.json": "{}", "other/x": "x"},
                {"memory-pack/notes.md": "no pack.json"}):
        assert unpack(app, pack_b64(tmp_path, bad)).returncode != 0, bad
        assert (app / PACK).read_text() == "{}"  # the good one is untouched
    assert unpack(app, "not base64 at all!!").returncode != 0


def test_unpack_pack_from_windows_tar_is_quiet(tmp_path):
    # Windows tar.exe (bsdtar) can add its own pax keywords; GNU tar's warnings would look like errors.
    b64 = pack_b64(tmp_path, {"memory-pack/pack.json": "{}"}, pax={"LIBARCHIVE.creationtime": "1733600000"})
    out = unpack(tmp_path / "opt", b64)
    assert out.returncode == 0 and out.stderr == ""


def stub(dir: Path, name: str, body: str) -> None:
    path = dir / name
    path.write_text("#!/bin/bash\n" + body + "\n")
    path.chmod(0o755)


def add_device_setup(tmp_path, sshd_says: str):
    """add-device.sh with stand-ins for the system tools; sshd -T prints `sshd_says`."""
    app, home, bin_, log = tmp_path / "opt", tmp_path / "tunnel", tmp_path / "bin", tmp_path / "log"
    shutil.copytree(ROOT / "server", app / "server")
    bin_.mkdir()
    (app / ".venv/bin").mkdir(parents=True)
    stub(app / ".venv/bin", "python", f'echo "python $*" >> {log}; echo DEVKEY-123')
    stub(bin_, "useradd", f'echo "useradd $*" >> {log}; mkdir -p "{home}"')
    stub(bin_, "usermod", f'echo "usermod $*" >> {log}')
    stub(bin_, "runuser", 'while [ "$1" != "--" ]; do shift; done; shift; exec "$@"')
    stub(bin_, "systemctl", f'echo "systemctl $*" >> {log}')
    stub(bin_, "sshd", f"printf '%s\\n' '{sshd_says}'")
    stub(bin_, "chown", "exit 0")
    env = {"PATH": f"{bin_}:/usr/bin:/bin", "JARVIS_APP": str(app), "JARVIS_TUNNEL_HOME": str(home)}
    return app, home, log, env


@linux_only
def test_add_device_flow(tmp_path):
    app, home, log, env = add_device_setup(tmp_path, "allowtcpforwarding no")
    stdin = KEY + " savan@PC\r\n" + pack_b64(tmp_path, {"memory-pack/pack.json": "{}"})
    out = subprocess.run(["bash", str(app / "server/add-device.sh"), "pc"], input=stdin,
                         capture_output=True, text=True, env=env)
    assert out.returncode == 0, out.stderr
    assert out.stdout == "DEVKEY-123\n"  # only the key: the PC installer saves it unseen
    keys = (home / ".ssh/authorized_keys").read_text()
    assert keys == 'restrict,port-forwarding,permitlisten="127.0.0.1:1",permitopen="127.0.0.1:8765" ' + KEY + " jarvis-pc\n"
    assert (app / PACK).exists()
    calls = log.read_text()
    assert "pair pc pc" in calls and "--quiet" in calls and "systemctl restart jarvis-core" in calls
    assert "usermod -p * jarvistunnel" in calls  # useradd leaves it locked ("!"); sshd refuses locked users
    assert "forwarding" in out.stderr  # sshd said forwarding is off: he is told
    bad = subprocess.run(["bash", str(app / "server/add-device.sh"), "pc"], input="ssh-rsa AAAA\n",
                         capture_output=True, text=True, env=env)
    assert bad.returncode != 0 and bad.stdout == ""
    assert subprocess.run(["bash", str(app / "server/add-device.sh"), "desktop"], input=KEY,
                          capture_output=True, text=True, env=env).returncode != 0


@linux_only
def test_add_device_warns_when_sshd_only_lets_some_users_in(tmp_path):
    # AllowUsers/AllowGroups without jarvistunnel: the tunnel would only ever get "Permission denied".
    for says, warned in (("allowusers root", True), ("allowgroups sudo", True),
                         ("allowusers root jarvistunnel", False), ("allowtcpforwarding yes", False)):
        app, _home, _log, env = add_device_setup(tmp_path / says.replace(" ", "_"), says)
        out = subprocess.run(["bash", str(app / "server/add-device.sh"), "pc"], input=KEY + "\n",
                             capture_output=True, text=True, env=env)
        assert out.returncode == 0 and out.stdout == "DEVKEY-123\n", out.stderr
        assert ("jarvistunnel" in out.stderr and "AllowUsers" in out.stderr) == warned, (says, out.stderr)


def test_install_has_no_website_steps():
    script = (ROOT / "server/install.sh").read_text()
    assert "caddy" not in script.lower() and "DOMAIN" not in script
    assert "Press Enter" not in script  # the memory pack never stops the install
    assert script.count("jarvis_core.setup_cli") == 1
    assert re.search(r"if \[ -t 0 \]; then\n(?:(?!\nfi\n).)*?jarvis_core\.setup_cli", script, re.S)
    assert "--setup-token" not in script  # the website and its setup token are gone
    assert 'rm -f "$APP/data/setup-token"' in script  # and a leftover one from an earlier run goes too


def test_server_folder():
    for gone in ("Caddyfile", "pair.sh"):
        assert not (ROOT / "server" / gone).exists(), gone
    for new in ("install.sh", "lib.sh", "add-device.sh", "jarvis-core.service"):
        assert (ROOT / "server" / new).exists(), new
    for old in ("vps-install.sh", "pair.sh", "Caddyfile", "jarvis-core.service"):
        assert not (ROOT / "deploy" / old).exists(), old


@pytest.mark.skipif(shutil.which("shellcheck") is None, reason="shellcheck not installed")
def test_server_scripts_pass_shellcheck():
    files = [str(p) for p in sorted((ROOT / "server").glob("*.sh"))]
    out = subprocess.run(["shellcheck", "-x", *files], capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0, out.stdout
