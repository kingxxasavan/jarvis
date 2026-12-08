"""The secrets.toml writer (setup and pair use it) and pair.py."""
import os
import sys
import tomllib

import pytest

from jarvis_core.secrets_file import update_secrets_file


def test_update_secrets_file_merges_device_keys_and_is_mode_600(tmp_path):
    path = tmp_path / "secrets.toml"
    path.write_text('nvidia_api_key = "n"\n[device_keys]\na = "1"\n')
    update_secrets_file(path, {"device_keys": {"b": "2"}, "ollama_api_key": "o"})
    data = tomllib.loads(path.read_text())
    assert data == {"nvidia_api_key": "n", "ollama_api_key": "o", "device_keys": {"a": "1", "b": "2"}}
    if sys.platform != "win32":
        assert path.stat().st_mode & 0o777 == 0o600


def test_update_secrets_file_creates_missing_file(tmp_path):
    path = tmp_path / "new" / "secrets.toml"
    update_secrets_file(path, {"device_keys": {"a": "1"}})
    assert tomllib.loads(path.read_text()) == {"device_keys": {"a": "1"}}


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_secrets_file_mode_600_even_when_it_existed_world_readable(tmp_path):
    path = tmp_path / "secrets.toml"
    path.write_text("")
    os.chmod(path, 0o644)
    update_secrets_file(path, {"ollama_api_key": "o"})
    assert path.stat().st_mode & 0o777 == 0o600


def test_pair_writes_key_and_preserves_others(tmp_path, capsys):
    from jarvis_core import pair

    path = tmp_path / "secrets.toml"
    path.write_text('ollama_api_key = "o"\n[device_keys]\nold = "oldkey"\n')
    pair.main(["pc1", "pc", "--secrets", str(path)])
    out = capsys.readouterr().out
    data = tomllib.loads(path.read_text())
    key = data["device_keys"]["pc1"]
    assert len(key) >= 32 and key in out and out.count(key) == 1
    assert data["device_keys"]["old"] == "oldkey" and data["ollama_api_key"] == "o"
    assert "installer" in out and "restart" in out.lower()


def test_pair_rejects_unknown_role(tmp_path, capsys):
    from jarvis_core import pair

    path = tmp_path / "secrets.toml"
    with pytest.raises(SystemExit) as e:
        pair.main(["x1", "phone", "--secrets", str(path)])
    assert e.value.code != 0 and not path.exists()


def test_secrets_write_fsyncs_file_before_replace(tmp_path, monkeypatch):
    calls = []
    real_fsync, real_replace = os.fsync, os.replace
    monkeypatch.setattr(os, "fsync", lambda fd: (calls.append("fsync"), real_fsync(fd))[1])
    monkeypatch.setattr(os, "replace", lambda a, b: (calls.append("replace"), real_replace(a, b))[1])
    update_secrets_file(tmp_path / "secrets.toml", {"ollama_api_key": "o"})
    assert calls.index("fsync") < calls.index("replace")
