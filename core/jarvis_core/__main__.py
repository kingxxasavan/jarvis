"""python -m jarvis_core [--settings settings.toml] [--secrets secrets.toml]"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import uvicorn
from jarvis_shared.config import ConfigError, Secrets, load_secrets, load_settings

from jarvis_core.app import create_app
from jarvis_core.notices import NoticeBoard

NOT_SET_UP = "I'm not set up yet, sir. Open the setup page."


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="jarvis_core")
    ap.add_argument("--settings", default="settings.toml", type=Path)
    ap.add_argument("--secrets", default="secrets.toml", type=Path)
    args = ap.parse_args(argv)
    notices = NoticeBoard()
    try:
        settings = load_settings(args.settings)
        if args.secrets.exists():
            secrets = load_secrets(args.secrets)
        else:
            secrets = Secrets()
            notices.post(NOT_SET_UP, "warn", speak=False)
    except ConfigError as exc:
        print(exc.spoken)
        sys.exit(1)
    app = create_app(settings, secrets, notices=notices)
    uvicorn.run(
        app, host=settings.server.host, port=settings.server.port,
        ws_max_size=64 * 1024,  # protocol frames are tiny; caps pre-auth memory use
        ws_ping_interval=5, ws_ping_timeout=5,  # a vanished PC frees the voice within ~10 s
    )


if __name__ == "__main__":
    main()
