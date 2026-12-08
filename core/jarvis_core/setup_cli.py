"""python -m jarvis_core.setup_cli --secrets P --settings P

First-run setup in the terminal; the server installer runs it. It asks the Ollama and NVIDIA keys that
are missing (hidden, each one checked) and writes them only into secrets.toml. The PC and Lenovo get
their device keys from add-device.sh over SSH.
"""
from __future__ import annotations

import argparse
import getpass
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx
from jarvis_shared.config import Secrets, Settings, load_secrets, load_settings

from jarvis_core.secrets_file import update_secrets_file

PROVIDERS = (("ollama", "Ollama"), ("nvidia", "NVIDIA"))
CHECK_TIMEOUT_S = 15


@dataclass
class Io:
    ask: Callable[[str], str]
    ask_secret: Callable[[str], str]
    say: Callable[[str], None]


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


def run_setup(*, secrets_path: Path, settings: Settings, io: Io,
              check: Callable[..., tuple[str, str]] = check_key) -> int:
    """Ask the missing AI keys and write them once at the end (Ctrl+C writes nothing)."""
    current = load_secrets(secrets_path) if Path(secrets_path).exists() else Secrets()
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
        io.say(f"Couldn't check the {label} key ({why}). Keeping it; "
               "curl -s localhost:8765/health shows if it works.")
        return key


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="jarvis_core.setup_cli")
    ap.add_argument("--secrets", default="secrets.toml", type=Path)
    ap.add_argument("--settings", default="settings.toml", type=Path)
    args = ap.parse_args(argv)
    io = Io(ask=input, ask_secret=getpass.getpass, say=print)
    try:
        return run_setup(secrets_path=args.secrets, settings=load_settings(args.settings), io=io)
    except (KeyboardInterrupt, EOFError):
        print("\nSetup stopped. Run the installer again to finish it.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
