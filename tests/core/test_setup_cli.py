"""Terminal setup: the Ollama and NVIDIA keys, hidden and checked (scripted terminal)."""
from __future__ import annotations

import json
import tomllib
from collections import deque
from pathlib import Path

import httpx
import pytest
from jarvis_shared.config import load_settings

from jarvis_core import pair
from jarvis_core.secrets_file import update_secrets_file
from jarvis_core.setup_cli import Io, check_key, first_model, run_setup

ROOT = Path(__file__).resolve().parents[2]
OLLAMA = "ollama-key-0123456789abcdef"
NVIDIA = "nvapi-key-0123456789abcdef"


class Term:
    """A scripted terminal: hidden answers come from `secrets`; an exception in it is raised."""

    def __init__(self, secrets=()) -> None:
        self.secrets = deque(secrets)
        self.said: list[str] = []
        self.asked: list[str] = []

    def _next(self, prompt: str) -> str:
        self.asked.append(prompt)
        value = self.secrets.popleft()
        if isinstance(value, BaseException):
            raise value
        return value

    def io(self) -> Io:
        return Io(ask=self._next, ask_secret=self._next, say=self.said.append)


def ok(*_args, **_kw):
    return ("ok", "")


@pytest.fixture
def secrets_path(tmp_path):
    return tmp_path / "secrets.toml"


def setup(secrets_path, term, check=ok):
    return run_setup(secrets_path=secrets_path, settings=load_settings(ROOT / "settings.toml"),
                     io=term.io(), check=check)


def stored(path: Path) -> dict:
    with open(path, "rb") as f:
        return tomllib.load(f)


def test_asks_only_the_two_ai_keys(secrets_path):
    term = Term([OLLAMA, NVIDIA])
    assert setup(secrets_path, term) == 0
    assert stored(secrets_path) == {"ollama_api_key": OLLAMA, "nvidia_api_key": NVIDIA}
    assert len(term.asked) == 2  # no password, no QR, no code


def test_rerun_asks_nothing_when_keys_exist(secrets_path):
    update_secrets_file(secrets_path, {"ollama_api_key": OLLAMA, "nvidia_api_key": NVIDIA})
    term = Term()
    assert setup(secrets_path, term) == 0
    assert term.asked == []


def test_asks_only_the_one_missing(secrets_path):
    update_secrets_file(secrets_path, {"ollama_api_key": OLLAMA})
    term = Term([NVIDIA])
    assert setup(secrets_path, term) == 0
    assert stored(secrets_path)["nvidia_api_key"] == NVIDIA
    assert len(term.asked) == 1 and "NVIDIA" in term.asked[0]


def test_refused_key_is_asked_again_and_blank_skips(secrets_path):
    def check(base_url, model, key, **_kw):
        return ("refused", "HTTP 401") if key == OLLAMA else ("ok", "")

    term = Term([OLLAMA, "", NVIDIA])
    assert setup(secrets_path, term, check) == 0
    data = stored(secrets_path)
    assert "ollama_api_key" not in data and data["nvidia_api_key"] == NVIDIA
    assert any("refused" in s for s in term.said)


def test_key_that_cant_be_checked_is_kept(secrets_path):
    term = Term([OLLAMA, NVIDIA])
    assert setup(secrets_path, term, lambda *a, **k: ("unknown", "timeout")) == 0
    assert stored(secrets_path)["ollama_api_key"] == OLLAMA
    said = "\n".join(term.said)
    assert "/status" not in said and "localhost:8765/health" in said  # there is no status page


def test_nothing_written_if_stopped_half_way(secrets_path):
    term = Term([OLLAMA, KeyboardInterrupt()])
    with pytest.raises(KeyboardInterrupt):
        setup(secrets_path, term)
    assert not secrets_path.exists()


def test_secrets_never_said(secrets_path):
    term = Term([OLLAMA, NVIDIA])
    setup(secrets_path, term)
    text = "\n".join(term.said)
    assert OLLAMA not in text and NVIDIA not in text


def test_old_website_keys_are_kept(secrets_path):
    # His secrets.toml may still hold the old website's entries: setup leaves them alone.
    update_secrets_file(secrets_path, {"web_password_hash": "h", "totp_seed": "S", "device_keys": {"pc": "P" * 43}})
    assert setup(secrets_path, Term([OLLAMA, NVIDIA])) == 0
    data = stored(secrets_path)
    assert data["web_password_hash"] == "h" and data["device_keys"] == {"pc": "P" * 43}


def test_setup_cli_takes_no_setup_token():
    from jarvis_core import setup_cli

    with pytest.raises(SystemExit):
        setup_cli.main(["--setup-token", "x"])


def test_core_has_no_website_libraries():
    deps = (ROOT / "core" / "pyproject.toml").read_text().lower()
    for lib in ("argon2", "jinja2", "pyotp", "multipart", "segno"):
        assert lib not in deps, lib


def test_check_key_reads_the_status():
    seen = []

    def answer(status):
        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(status, json={})
        return httpx.MockTransport(handler)

    base = "https://ollama.com/v1"
    assert check_key(base, "gemma4:31b", "k1", transport=answer(200)) == ("ok", "")
    assert check_key(base, "gemma4:31b", "k1", transport=answer(401))[0] == "refused"
    assert check_key(base, "gemma4:31b", "k1", transport=answer(403))[0] == "refused"
    assert check_key(base, "gemma4:31b", "k1", transport=answer(500))[0] == "unknown"

    def down(request):
        raise httpx.ConnectError("no route")

    assert check_key(base, "gemma4:31b", "k1", transport=httpx.MockTransport(down))[0] == "unknown"
    req = seen[0]
    body = json.loads(req.content)
    assert str(req.url) == "https://ollama.com/v1/chat/completions"
    assert req.headers["authorization"] == "Bearer k1"
    assert body["max_tokens"] == 1 and body["model"] == "gemma4:31b"


def test_first_model_prefers_fast():
    settings = load_settings(ROOT / "settings.toml")
    assert first_model(settings, "ollama") == "gemma4:31b"
    assert first_model(settings, "nvidia") == "nvidia/nemotron-3-ultra-550b-a55b"
    assert first_model(settings, "nobody") is None


def test_pair_new_device_key_merges(tmp_path):
    path = tmp_path / "secrets.toml"
    update_secrets_file(path, {"device_keys": {"pc": "P" * 43}, "ollama_api_key": "o"})
    key = pair.new_device_key(path, "lenovo")
    data = stored(path)
    assert data["device_keys"] == {"pc": "P" * 43, "lenovo": key}
    assert data["ollama_api_key"] == "o"
    assert len(key) == 43 and key.replace("-", "").replace("_", "").isalnum()


def test_pair_quiet_prints_only_the_key(tmp_path, capsys):
    path = tmp_path / "secrets.toml"
    pair.main(["lenovo", "lenovo", "--secrets", str(path), "--quiet"])
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 1 and len(out[0]) == 43
    assert stored(path)["device_keys"]["lenovo"] == out[0]
