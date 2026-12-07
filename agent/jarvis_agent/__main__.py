"""Entry point: python -m jarvis_agent --role pc [--config agent.toml] [--secrets agent.secrets.toml]."""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from jarvis_agent.config import load_agent_config, load_agent_key
from jarvis_agent.link import Link
from jarvis_shared.config import ConfigError


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="jarvis_agent")
    p.add_argument("--role", choices=["pc", "lenovo"], help="overrides the config's role")
    p.add_argument("--config", type=Path, default=Path("agent.toml"))
    p.add_argument("--secrets", type=Path, default=Path("agent.secrets.toml"))
    return p


async def _amain(args: argparse.Namespace) -> None:
    cfg = load_agent_config(args.config)
    key = load_agent_key(args.secrets)
    role = args.role or cfg.link.role
    link = Link(
        cfg.link.url, cfg.link.device_id, role, key.get_secret_value(),
        lambda text: print(f"[notice] {text}", flush=True),
    )
    task = asyncio.create_task(link.run())
    try:
        while True:
            msg = await link.inbox.get()
            print(f"[server] {msg.model_dump_json()}", flush=True)
    finally:
        await link.stop()
        await task


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO)
    args = _parser().parse_args(argv)
    try:
        asyncio.run(_amain(args))
    except ConfigError as exc:
        print(exc.spoken, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
