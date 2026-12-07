import pytest

from jarvis_agent.config import TunnelSettings, load_agent_config, load_agent_key
from jarvis_shared.config import ConfigError


def test_loads_example_config():
    cfg = load_agent_config("agent/agent.example.toml")
    assert cfg.link.url == "ws://127.0.0.1:18765/ws/device"  # the SSH tunnel's local end
    assert (cfg.link.device_id, cfg.link.role) == ("pc", "pc")
    assert (cfg.listen.barge_in_ms, cfg.listen.follow_up_s, cfg.listen.wake_threshold) == (250, 8, 0.5)


def test_key_loaded_as_secret(tmp_path):
    p = tmp_path / "s.toml"
    p.write_text('key = "abc123"\n')
    key = load_agent_key(p)
    assert key.get_secret_value() == "abc123"
    assert "abc123" not in repr(key)


def test_missing_files_and_empty_key_raise_spoken_errors(tmp_path):
    with pytest.raises(ConfigError) as e:
        load_agent_config(tmp_path / "nope.toml")
    assert "sir" in e.value.spoken
    with pytest.raises(ConfigError):
        load_agent_key(tmp_path / "nope.toml")
    p = tmp_path / "s.toml"
    p.write_text('key = ""\n')
    with pytest.raises(ConfigError):
        load_agent_key(p)


def test_example_config_has_voice_and_barge_in_mode():
    cfg = load_agent_config("agent/agent.example.toml")
    assert cfg.listen.barge_in == "speech"
    assert cfg.voice.enabled is True and cfg.voice.models_dir == "agent/models"
    assert cfg.voice.stt_device == "auto"


def test_bad_barge_in_mode_is_a_spoken_error(tmp_path):
    p = tmp_path / "a.toml"
    p.write_text('[link]\nurl = "wss://x/ws/device"\n[listen]\nbarge_in = "shout"\n')
    with pytest.raises(ConfigError):
        load_agent_config(p)


def test_config_reads_tunnel(tmp_path):
    p = tmp_path / "agent.toml"
    p.write_text('[link]\nurl = "ws://127.0.0.1:18765/ws/device"\n\n[tunnel]\nhost = "162.35.187.227"\n')
    t = load_agent_config(p).tunnel
    assert t == TunnelSettings(host="162.35.187.227")
    assert (t.port, t.user, t.key, t.local_port, t.remote_port) == (22, "jarvistunnel", "agent.ssh_key", 18765, 8765)
    p.write_text('[link]\nurl = "wss://x/ws/device"\n')
    assert load_agent_config(p).tunnel is None  # no [tunnel]: the link goes straight out


def test_example_config_has_a_tunnel():
    t = load_agent_config("agent/agent.example.toml").tunnel
    assert t is not None and t.user == "jarvistunnel" and t.local_port == 18765
