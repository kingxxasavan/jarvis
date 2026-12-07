"""Agent entry point: finding the voice files, with fallbacks for the optional ones."""
from __future__ import annotations

import asyncio

import pytest

from jarvis_agent.__main__ import _parser, voice_files
from jarvis_shared.config import ConfigError


def test_missing_piper_voice_is_a_clear_error(tmp_path):
    with pytest.raises(ConfigError) as e:
        voice_files(tmp_path)
    assert "jarvis-high.onnx" in str(e.value)
    assert "sir" in e.value.spoken


def test_missing_wake_models_are_a_clear_error(tmp_path):
    (tmp_path / "jarvis-high.onnx").write_bytes(b"x")
    (tmp_path / "jarvis-high.onnx.json").write_text("{}")
    with pytest.raises(ConfigError) as e:
        voice_files(tmp_path)
    assert "openwakeword" in str(e.value)


def _minimum(tmp_path):
    (tmp_path / "jarvis-high.onnx").write_bytes(b"x")
    (tmp_path / "jarvis-high.onnx.json").write_text("{}")
    oww = tmp_path / "openwakeword"
    oww.mkdir()
    for f in ("melspectrogram.onnx", "embedding_model.onnx", "hey_jarvis_v0.1.onnx"):
        (oww / f).write_bytes(b"x")


def test_optional_models_fall_back(tmp_path):
    _minimum(tmp_path)
    f = voice_files(tmp_path)
    assert f.piper == tmp_path / "jarvis-high.onnx"
    assert f.wake_dir == tmp_path / "openwakeword"
    assert f.custom_wake is None and f.vad is None and f.turn is None
    assert f.whisper == "large-v3-turbo"  # downloaded on first run


def test_optional_models_used_when_present(tmp_path):
    _minimum(tmp_path)
    for name in ("jarvis.onnx", "silero_vad.onnx", "smart-turn-v3.2-cpu.onnx"):
        (tmp_path / name).write_bytes(b"x")
    (tmp_path / "whisper-large-v3-turbo").mkdir()
    (tmp_path / "whisper-large-v3-turbo" / "model.bin").write_bytes(b"x")
    f = voice_files(tmp_path)
    assert f.custom_wake == tmp_path / "jarvis.onnx"
    assert f.vad == tmp_path / "silero_vad.onnx"
    assert f.turn == tmp_path / "smart-turn-v3.2-cpu.onnx"
    assert f.whisper == str(tmp_path / "whisper-large-v3-turbo")


def test_cli_flags():
    a = _parser().parse_args(["--role", "lenovo", "--no-voice", "--latency", "10"])
    assert a.role == "lenovo" and a.no_voice and a.latency == 10


def test_log_file_gets_errors_when_there_is_no_console(tmp_path):
    from jarvis_agent.__main__ import main

    log = tmp_path / "logs" / "agent.log"
    rc = main(["--config", str(tmp_path / "nope.toml"), "--log-file", str(log)])
    assert rc == 1
    assert "sir" in log.read_text()


def test_fetch_models_downloads_hey_jarvis_into_the_models_folder(tmp_path):
    from jarvis_agent.__main__ import fetch_models

    calls = []
    fetch_models(tmp_path, download=lambda names, target_directory: calls.append((names, target_directory)))
    assert calls == [(["hey_jarvis_v0.1"], str(tmp_path / "openwakeword"))]


def test_check_loads_the_voice_and_says_ready():
    import numpy as np

    from jarvis_agent.__main__ import READY_LINE, check
    from jarvis_agent.config import AgentConfig

    said, played = [], []

    class Voice:
        device = "cpu"

        def synth(self, text):
            said.append(text)
            return np.ones(10, np.float32), 22050

    class Player:
        def play(self, a, r):
            played.append(r)

        def wait_done(self, timeout=None):
            return True

        def close(self):
            pass

    cfg = AgentConfig.model_validate({"link": {"url": "wss://x/ws/device"}})
    report = check(cfg, build=lambda c: (object(), Voice(), Player()))
    assert said == [READY_LINE] and played == [22050]
    assert "voice: cpu" in report


def test_cli_has_install_helpers():
    a = _parser().parse_args(["--fetch-models", "--check", "--log-file", "x.log"])
    assert a.fetch_models and a.check and str(a.log_file) == "x.log"


def test_whisper_folder_that_is_not_a_faster_whisper_model_is_skipped(tmp_path):
    _minimum(tmp_path)
    (tmp_path / "whisper-large-v3-turbo").mkdir()  # e.g. a transformers copy, no model.bin
    assert voice_files(tmp_path).whisper == "large-v3-turbo"


def test_unexpected_crash_is_written_to_the_log(tmp_path, monkeypatch):
    import jarvis_agent.__main__ as m

    cfg = tmp_path / "agent.toml"
    cfg.write_text('[link]\nurl = "ws://127.0.0.1:9/ws/device"\n')
    key = tmp_path / "agent.secrets.toml"
    key.write_text('key = "abcdefghijklmnopqrstuvwxyz"\n')

    def boom(c):
        raise OSError("no microphone found")

    monkeypatch.setattr(m, "build_voice", boom)
    log = tmp_path / "agent.log"
    rc = m.main(["--config", str(cfg), "--secrets", str(key), "--log-file", str(log)])
    assert rc == 1
    text = log.read_text()
    assert "no microphone found" in text and "Traceback" in text
    assert "abcdefghijklmnopqrstuvwxyz" not in text


def test_check_lets_the_last_word_finish_before_closing():
    import numpy as np

    from jarvis_agent.__main__ import check
    from jarvis_agent.config import AgentConfig

    calls = []

    class Voice:
        device = "cpu"

        def synth(self, text):
            return np.ones(10, np.float32), 22050

    class Player:
        def play(self, a, r):
            calls.append("play")

        def wait_done(self, timeout=None):
            calls.append("wait")
            return True

        def close(self):
            calls.append("close")

    cfg = AgentConfig.model_validate({"link": {"url": "wss://x/ws/device"}})
    check(cfg, build=lambda c: (object(), Voice(), Player()), sleep=lambda s: calls.append(s))
    assert calls[:2] == ["play", "wait"] and calls[-1] == "close"
    assert any(isinstance(c, float) and c >= 0.3 for c in calls[2:-1])


def test_tunnel_runs_with_the_agent_and_stops_on_exit(tmp_path, monkeypatch):
    import jarvis_agent.__main__ as m

    cfg = tmp_path / "agent.toml"
    cfg.write_text('[link]\nurl = "ws://127.0.0.1:9/ws/device"\n\n[tunnel]\nhost = "10.0.0.1"\n')
    key = tmp_path / "agent.secrets.toml"
    key.write_text('key = "abcdefghijklmnopqrstuvwxyz"\n')
    seen = []

    class FakeTunnel:
        def __init__(self, settings):
            seen.append(("made", settings.host))

        async def run(self):
            seen.append("run")
            await asyncio.Event().wait()

        async def stop(self):
            seen.append("stop")

    def boom(c):
        raise OSError("no microphone found")

    monkeypatch.setattr(m, "Tunnel", FakeTunnel)
    monkeypatch.setattr(m, "build_voice", boom)
    rc = m.main(["--config", str(cfg), "--secrets", str(key), "--log-file", str(tmp_path / "a.log")])
    assert rc == 1
    assert seen == [("made", "10.0.0.1"), "run", "stop"]
