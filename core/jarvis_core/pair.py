"""python -m jarvis_core.pair <device_id> <role> [--secrets secrets.toml] [--quiet]"""
from __future__ import annotations

import argparse
import secrets as pysecrets
from pathlib import Path

from jarvis_core.secrets_file import update_secrets_file

ROLES = ("pc", "lenovo")


def new_device_key(secrets_path: Path, device_id: str) -> str:
    """Make a key for one machine, store it in secrets.toml and return it."""
    key = pysecrets.token_urlsafe(32)
    update_secrets_file(secrets_path, {"device_keys": {device_id: key}})
    return key


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="jarvis_core.pair")
    ap.add_argument("device_id")
    ap.add_argument("role", choices=ROLES)
    ap.add_argument("--secrets", default="secrets.toml", type=Path)
    ap.add_argument("--quiet", action="store_true", help="print only the key (for add-device.sh)")
    args = ap.parse_args(argv)
    key = new_device_key(args.secrets, args.device_id)
    if args.quiet:
        print(key)
        return
    print(f"Device key for {args.device_id} ({args.role}), shown once:")
    print(key)
    print("Paste it into the agent installer when it asks for the device key.")
    print("Restart the running core so it accepts the new key.")


if __name__ == "__main__":
    main()
