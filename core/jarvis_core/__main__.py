"""python -m jarvis_core [--settings settings.toml] [--secrets secrets.toml] [--log-file logs/core.log]

--log-file sends all output to a file: on the PC the core can run hidden at logon (pythonw has no console).
"""
from __future__ import annotations

import argparse
import logging
import sys
import traceback
from pathlib import Path

import uvicorn
from jarvis_shared.config import ConfigError, Secrets, load_secrets, load_settings

from jarvis_core.app import create_app
from jarvis_core.notices import NoticeBoard

LOG_MAX_BYTES = 5_000_000


def _open_log(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size > LOG_MAX_BYTES:
        path.replace(path.with_name(path.name + ".1"))
    return open(path, "a", encoding="utf-8", buffering=1)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="jarvis_core")
    ap.add_argument("--settings", default="settings.toml", type=Path)
    ap.add_argument("--secrets", default="secrets.toml", type=Path)
    ap.add_argument("--log-file", type=Path, help="write all output here instead of the console")
    args = ap.parse_args(argv)
    saved = sys.stdout, sys.stderr
    stream = _open_log(args.log_file) if args.log_file else None
    if stream is not None:
        sys.stdout = sys.stderr = stream
    try:
        _run(args)
    except SystemExit:
        raise
    except Exception:  # hidden at logon, this file is the only trace
        print("Jarvis core stopped on an error:", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        raise SystemExit(1) from None
    finally:
        if stream is not None:
            sys.stdout, sys.stderr = saved
            stream.close()


def _run(args: argparse.Namespace) -> None:
    if not logging.getLogger().handlers:  # the core's own log lines (uvicorn sets up only its own)
        logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                            format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    notices = NoticeBoard()
    try:
        settings = load_settings(args.settings)
        if args.secrets.exists():
            secrets = load_secrets(args.secrets)
        else:
            secrets = Secrets()  # not set up yet: server/install.sh writes it
    except ConfigError as exc:
        print(exc.spoken)
        sys.exit(1)
    app = create_app(settings, secrets, notices=notices)
    server = uvicorn.Server(uvicorn.Config(
        app, host=settings.server.host, port=settings.server.port,
        ws_max_size=64 * 1024,  # protocol frames are tiny; caps pre-auth memory use
        ws_ping_interval=5, ws_ping_timeout=5,  # a vanished PC frees the voice within ~10 s
        proxy_headers=False,  # no proxy in front: the peer address is the real one
    ))
    server.run()


if __name__ == "__main__":
    main()
