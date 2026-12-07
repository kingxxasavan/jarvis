"""Agent entry point: finding the voice files, with fallbacks for the optional ones."""
from __future__ import annotations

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
    f = voice_files(tmp_path)
    assert f.custom_wake == tmp_path / "jarvis.onnx"
    assert f.vad == tmp_path / "silero_vad.onnx"
    assert f.turn == tmp_path / "smart-turn-v3.2-cpu.onnx"
    assert f.whisper == str(tmp_path / "whisper-large-v3-turbo")


def test_cli_flags():
    a = _parser().parse_args(["--role", "lenovo", "--no-voice", "--latency", "10"])
    assert a.role == "lenovo" and a.no_voice and a.latency == 10
