"""Terminal setup: password, two-step code, AI keys, device keys (scripted terminal)."""
from __future__ import annotations

import json
import tomllib
from collections import deque
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pyotp
import pytest
from jarvis_shared.config import ServerSettings, load_settings

from jarvis_core import pair
from jarvis_core.auth import update_secrets_file, verify_password
from jarvis_core.setup_cli import Io, check_key, first_model, run_setup

ROOT = Path(__file__).resolve().parents[2]
PASSWORD = "correct horse battery"
OLLAMA = "ollama-key-0123456789abcdef"
NVIDIA = "nvapi-key-0123456789abcdef"


class Term:
    """A scripted terminal. A visible answer or hidden answer may be a callable (gets the seed)."""

    def __init__(self, answers=(), secrets=()) -> None:
        self.answers = deque(answers)
        self.secrets = deque(secrets)
        self.said: list[str] = []
        self.seed: str | None = None
        self.asked: list[str] = []

    def _next(self, queue: deque, prompt: str) -> str:
        self.asked.append(prompt)
        value = queue.popleft()
        if isinstance(value, BaseException):
            raise value
        return value(self) if callable(value) else value

    def io(self) -> Io:
        return Io(
            ask=lambda prompt: self._next(self.answers, prompt),
            ask_secret=lambda prompt: self._next(self.secrets, prompt),
            say=self.said.append,
            show_qr=self._qr,
        )

    def _qr(self, uri: str) -> None:
        self.seed = parse_qs(urlparse(uri).query)["secret"][0]


def right_code(term: Term) -> str:
    return pyotp.TOTP(term.seed).now()


def ok(*_args, **_kw):
    return ("ok", "")


@pytest.fixture
def paths(tmp_path):
    token = tmp_path / "data" / "setup-token"
    token.parent.mkdir()
    token.write_text("x" * 22)
    return tmp_path / "secrets.toml", token


def settings_with(web: bool):
    settings = load_settings(ROOT / "settings.toml")
    return settings.model_copy(update={"server": ServerSettings(web=web)})


def setup(paths, term, check=ok, web=True):
    secrets_path, token = paths
    return run_setup(secrets_path=secrets_path, settings=settings_with(web),
                     setup_token_path=token, io=term.io(), check=check)


def stored(path: Path) -> dict:
    with open(path, "rb") as f:
        return tomllib.load(f)


def test_full_setup_writes_everything_once(paths):
    term = Term(answers=[right_code], secrets=[PASSWORD, PASSWORD, OLLAMA, NVIDIA])
    assert setup(paths, term) == 0
    data = stored(paths[0])
    assert verify_password(data["web_password_hash"], PASSWORD)
    assert data["totp_seed"] == term.seed
    assert data["ollama_api_key"] == OLLAMA and data["nvidia_api_key"] == NVIDIA
    assert set(data["device_keys"]) == {"pc", "lenovo"}
    assert not paths[1].exists()


def test_short_or_mismatched_password_is_asked_again(paths):
    term = Term(answers=[right_code], secrets=[
        "short", "short",
        "first long password", "other long password",
        PASSWORD, PASSWORD, OLLAMA, NVIDIA])
    assert setup(paths, term) == 0
    assert verify_password(stored(paths[0])["web_password_hash"], PASSWORD)


def test_wrong_code_is_asked_again(paths):
    term = Term(answers=["000000", right_code], secrets=[PASSWORD, PASSWORD, OLLAMA, NVIDIA])
    assert setup(paths, term) == 0
    assert stored(paths[0])["totp_seed"] == term.seed
    assert any("not right" in s for s in term.said)


def test_refused_key_is_asked_again_and_blank_skips(paths):
    def check(base_url, model, key, **_kw):
        return ("refused", "HTTP 401") if key == OLLAMA else ("ok", "")

    term = Term(answers=[right_code], secrets=[PASSWORD, PASSWORD, OLLAMA, "", NVIDIA])
    assert setup(paths, term, check) == 0
    data = stored(paths[0])
    assert "ollama_api_key" not in data and data["nvidia_api_key"] == NVIDIA
    assert any("refused" in s for s in term.said)


def test_key_that_cant_be_checked_is_kept(paths):
    term = Term(answers=[right_code], secrets=[PASSWORD, PASSWORD, OLLAMA, NVIDIA])
    assert setup(paths, term, lambda *a, **k: ("unknown", "timeout")) == 0
    assert stored(paths[0])["ollama_api_key"] == OLLAMA


def test_already_set_up_only_adds_missing_device_keys(paths):
    update_secrets_file(paths[0], {"web_password_hash": "h", "device_keys": {"pc": "P" * 43}})
    term = Term()
    assert setup(paths, term) == 0
    data = stored(paths[0])
    assert term.asked == []
    assert data["device_keys"]["pc"] == "P" * 43 and len(data["device_keys"]["lenovo"]) == 43
    assert data["web_password_hash"] == "h"


def test_nothing_written_if_stopped_half_way(paths):
    term = Term(answers=[right_code], secrets=[PASSWORD, PASSWORD, OLLAMA, KeyboardInterrupt()])
    with pytest.raises(KeyboardInterrupt):
        setup(paths, term)
    assert not paths[0].exists()
    assert paths[1].exists()  # the web setup still works


def test_secrets_never_said(paths):
    term = Term(answers=[right_code], secrets=[PASSWORD, PASSWORD, OLLAMA, NVIDIA])
    setup(paths, term)
    text = "\n".join(term.said)
    assert PASSWORD not in text and OLLAMA not in text and NVIDIA not in text
    for key in stored(paths[0])["device_keys"].values():
        assert text.count(key) == 1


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


# ---- website off: the PC and Lenovo come in over SSH -------------------------

def test_web_off_asks_only_the_missing_ai_keys(paths):
    term = Term(secrets=[OLLAMA, NVIDIA])
    assert setup(paths, term, web=False) == 0
    data = stored(paths[0])
    assert data == {"ollama_api_key": OLLAMA, "nvidia_api_key": NVIDIA}
    assert term.seed is None and len(term.asked) == 2  # no password, no QR, no code


def test_web_off_rerun_asks_nothing_when_keys_exist(paths):
    update_secrets_file(paths[0], {"ollama_api_key": OLLAMA, "nvidia_api_key": NVIDIA})
    term = Term()
    assert setup(paths, term, web=False) == 0
    assert term.asked == []


def test_web_off_asks_only_the_one_missing(paths):
    update_secrets_file(paths[0], {"ollama_api_key": OLLAMA})
    term = Term(secrets=[NVIDIA])
    assert setup(paths, term, web=False) == 0
    assert stored(paths[0])["nvidia_api_key"] == NVIDIA
    assert len(term.asked) == 1 and "NVIDIA" in term.asked[0]


def test_pair_quiet_prints_only_the_key(tmp_path, capsys):
    path = tmp_path / "secrets.toml"
    pair.main(["lenovo", "lenovo", "--secrets", str(path), "--quiet"])
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 1 and len(out[0]) == 43
    assert stored(path)["device_keys"]["lenovo"] == out[0]
