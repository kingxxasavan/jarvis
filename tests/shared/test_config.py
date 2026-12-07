import os
from pathlib import Path

import pytest

from jarvis_shared.config import ConfigError, load_secrets, load_settings

REPO = Path(__file__).resolve().parents[2]


def write_example(tmp_path: Path, ollama: str = "placeholder-key") -> Path:
    path = tmp_path / "secrets.toml"
    path.write_text(
        f'ollama_api_key = "{ollama}"\n'
        'nvidia_api_key = "nv-placeholder"\n'
        '[device_keys]\n'
        'pc = "dev-placeholder"\n',
        encoding="utf-8",
    )
    return path


def test_settings_load_defaults():
    s = load_settings(REPO / "settings.toml")
    assert s.llm.chains["fast"][0] == "ollama:gemma4:31b"
    assert s.llm.cooldown_s == 60
    assert s.server.port == 8765
    assert s.listen.barge_in_ms == 250
    assert s.listen.follow_up_s == 8
    assert s.listen.wake_threshold == 0.5
    assert s.memory.db_path == "data/memory.sqlite"
    assert s.providers["ollama"] == "https://ollama.com/v1"


def test_missing_secrets_file_is_spoken_error(tmp_path):
    with pytest.raises(ConfigError) as e:
        load_secrets(tmp_path / "secrets.toml")
    assert "secrets file" in e.value.spoken


def test_missing_settings_file_is_spoken_error(tmp_path):
    with pytest.raises(ConfigError):
        load_settings(tmp_path / "settings.toml")


def test_secrets_load_values(tmp_path):
    s = load_secrets(write_example(tmp_path, ollama="ok-123456"))
    assert s.ollama_api_key.get_secret_value() == "ok-123456"
    assert s.device_keys["pc"].get_secret_value() == "dev-placeholder"
    assert s.totp_seed is None


def test_secret_values_never_in_repr(tmp_path):
    s = load_secrets(write_example(tmp_path, ollama="ok-123456"))
    assert "ok-123456" not in repr(s) and "ok-123456" not in str(s)


def test_secrets_not_exported_to_environ(tmp_path):
    before = dict(os.environ)
    load_secrets(write_example(tmp_path))
    assert dict(os.environ) == before
