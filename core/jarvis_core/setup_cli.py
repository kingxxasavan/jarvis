"""python -m jarvis_core.setup_cli --secrets P --settings P --setup-token P

First-run setup in the terminal; the server installer runs it. With the website off (settings.toml,
the PC and Lenovo come in over SSH) it only asks the AI keys that are missing. With the website on it is
the /setup page in text: password, two-step QR code (shown once, with its seed), AI keys, and the device
keys for the PC and the Lenovo (shown once). Everything typed is hidden and goes only into secrets.toml.
"""
from __future__ import annotations

import argparse
import contextlib
import getpass
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx
import pyotp
import segno
from jarvis_shared.config import Secrets, Settings, load_secrets, load_settings

from jarvis_core.auth import hash_password, update_secrets_file
from jarvis_core.pair import new_device_key
from jarvis_core.web import MIN_PASSWORD

PROVIDERS = (("ollama", "Ollama"), ("nvidia", "NVIDIA"))
DEVICES = ("pc", "lenovo")
DEVICE_NAMES = {"pc": "main PC", "lenovo": "Lenovo"}
CHECK_TIMEOUT_S = 15


@dataclass
class Io:
    ask: Callable[[str], str]
    ask_secret: Callable[[str], str]
    say: Callable[[str], None]
    show_qr: Callable[[str], None]


def check_key(base_url: str, model: str, key: str, *,
              transport: httpx.BaseTransport | None = None) -> tuple[str, str]:
    """One-token chat call. ("ok", ""), ("refused", "HTTP 401") or ("unknown", why)."""
    body = {"model": model, "messages": [{"role": "user", "content": "hi"}], "max_tokens": 1}
    try:
        with httpx.Client(base_url=base_url.rstrip("/") + "/", transport=transport,
                          timeout=CHECK_TIMEOUT_S) as client:
            resp = client.post("chat/completions", json=body,
                               headers={"Authorization": f"Bearer {key}"})
    except httpx.HTTPError as exc:
        return "unknown", type(exc).__name__  # never the message: keep the key out of it
    if resp.status_code in (401, 403):
        return "refused", f"HTTP {resp.status_code}"
    if resp.status_code >= 400:
        return "unknown", f"HTTP {resp.status_code}"
    return "ok", ""


def first_model(settings: Settings, provider: str) -> str | None:
    chains = settings.llm.chains
    for name in ["fast", *(n for n in chains if n != "fast")]:
        for ref in chains.get(name, []):
            prov, _, model = ref.partition(":")
            if prov == provider and model:
                return model
    return None


def run_setup(*, secrets_path: Path, settings: Settings, setup_token_path: Path, io: Io,
              check: Callable[..., tuple[str, str]] = check_key,
              devices: tuple[str, ...] = DEVICES) -> int:
    secrets_path = Path(secrets_path)
    current = load_secrets(secrets_path) if secrets_path.exists() else Secrets()
    if not settings.server.web:
        return _ai_keys_only(secrets_path, settings, io, check, current)
    if current.web_password_hash:
        io.say("Already set up (password and two-step code). Going on to the device keys.")
    else:
        password = _ask_password(io)
        seed = _ask_code(io)
        keys = {}
        for provider, label in PROVIDERS:
            key = _ask_key(io, settings, provider, label, check)
            if key:
                keys[f"{provider}_api_key"] = key
        # One write after the last question: stopping half way leaves nothing behind.
        update_secrets_file(secrets_path, {
            "web_password_hash": hash_password(password), "totp_seed": seed, **keys})
        with contextlib.suppress(FileNotFoundError):
            Path(setup_token_path).unlink()
        io.say("Saved. The setup page is closed now; log in at /login with the password and a code.")
    missing = [d for d in devices if d not in current.device_keys]
    for device in missing:
        key = new_device_key(secrets_path, device)
        io.say(f"\nDevice key for the {DEVICE_NAMES.get(device, device)} ({device}). It's shown once:"
               " paste it into the installer on that machine.")
        io.say(key)
    if not missing:
        io.say("The device keys already exist. Make a new one with: sudo bash server/pair.sh <id> <role>")
    return 0


def _ai_keys_only(secrets_path: Path, settings: Settings, io: Io,
                  check: Callable[..., tuple[str, str]], current: Secrets) -> int:
    """No website: the devices come in over SSH, so only the AI keys are needed here."""
    missing = [(p, label) for p, label in PROVIDERS if getattr(current, f"{p}_api_key") is None]
    if not missing:
        io.say("Both AI keys are already set.")
        return 0
    keys = {}
    for provider, label in missing:
        key = _ask_key(io, settings, provider, label, check)
        if key:
            keys[f"{provider}_api_key"] = key
    if keys:
        update_secrets_file(secrets_path, keys)
        io.say("Saved.")
    return 0


def _ask_password(io: Io) -> str:
    while True:
        first = io.ask_secret(
            f"Pick a password for the Jarvis website (at least {MIN_PASSWORD} characters): ")
        if len(first) < MIN_PASSWORD:
            io.say(f"That's shorter than {MIN_PASSWORD} characters. Try again.")
            continue
        if io.ask_secret("Type it again: ") != first:
            io.say("They don't match. Try again.")
            continue
        return first


def _ask_code(io: Io) -> str:
    seed = pyotp.random_base32()
    totp = pyotp.TOTP(seed)
    io.say("\nScan this with your authenticator app (Google Authenticator, Authy, Microsoft...):")
    io.show_qr(totp.provisioning_uri(name="owner", issuer_name="Jarvis"))
    io.say(f"Can't scan it? Add it by hand with this key: {seed}")
    while True:
        code = io.ask("Type the 6-digit code the app shows: ").strip().replace(" ", "")
        if totp.verify(code, valid_window=1):
            return seed
        io.say("That code is not right. Wait for the next one and try again.")


def _ask_key(io: Io, settings: Settings, provider: str, label: str,
             check: Callable[..., tuple[str, str]]) -> str | None:
    url, model = settings.providers.get(provider), first_model(settings, provider)
    while True:
        key = io.ask_secret(f"{label} API key (typing is hidden; leave empty to skip): ").strip()
        if not key:
            io.say(f"No {label} key. Jarvis won't use {label} until you add one.")
            return None
        if not url or not model:
            return key
        io.say(f"Checking the {label} key...")
        status, why = check(url, model, key)
        if status == "ok":
            io.say(f"{label} key works.")
            return key
        if status == "refused":
            io.say(f"{label} refused that key ({why}). Paste it again, or leave it empty to skip.")
            continue
        io.say(f"Couldn't check the {label} key ({why}). Keeping it; /status shows if it works.")
        return key


def _show_qr(uri: str) -> None:
    # Half-height blocks: 23 lines instead of 45, so it fits an SSH window. Drawn for a dark
    # terminal; on a light one the colours flip, which is why the seed is printed too.
    segno.make(uri, error="m").terminal(compact=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="jarvis_core.setup_cli")
    ap.add_argument("--secrets", default="secrets.toml", type=Path)
    ap.add_argument("--settings", default="settings.toml", type=Path)
    ap.add_argument("--setup-token", default="data/setup-token", type=Path)
    args = ap.parse_args(argv)
    io = Io(ask=input, ask_secret=getpass.getpass, say=print, show_qr=_show_qr)
    try:
        return run_setup(secrets_path=args.secrets, settings=load_settings(args.settings),
                         setup_token_path=args.setup_token, io=io)
    except (KeyboardInterrupt, EOFError):
        print("\nSetup stopped. Run the installer again to finish it.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
