"""python -m jarvis_core [--settings settings.toml] [--secrets secrets.toml]"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import uvicorn
from jarvis_shared.config import ConfigError, Secrets, load_secrets, load_settings

from jarvis_core.app import create_app
from jarvis_core.notices import NoticeBoard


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
            secrets = Secrets()  # create_app posts the "not set up" notice
    except ConfigError as exc:
        print(exc.spoken)
        sys.exit(1)
    server: uvicorn.Server | None = None

    def restart() -> None:  # the service manager starts the process again
        if server is not None:
            server.should_exit = True

    app = create_app(settings, secrets, notices=notices, secrets_path=args.secrets, restart=restart)
    server = uvicorn.Server(uvicorn.Config(
        app, host=settings.server.host, port=settings.server.port,
        ws_max_size=64 * 1024,  # protocol frames are tiny; caps pre-auth memory use
        ws_ping_interval=5, ws_ping_timeout=5,  # a vanished PC frees the voice within ~10 s
        proxy_headers=True, forwarded_allow_ips="127.0.0.1,::1",  # only Caddy on this host; ignores FORWARDED_ALLOW_IPS
    ))
    server.run()


if __name__ == "__main__":
    main()
