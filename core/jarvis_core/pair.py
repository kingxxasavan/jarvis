"""python -m jarvis_core.pair <device_id> <role> [--secrets secrets.toml]"""
from __future__ import annotations

import argparse
import secrets as pysecrets
from pathlib import Path

from jarvis_core.auth import update_secrets_file

ROLES = ("pc", "lenovo")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="jarvis_core.pair")
    ap.add_argument("device_id")
    ap.add_argument("role", choices=ROLES)
    ap.add_argument("--secrets", default="secrets.toml", type=Path)
    args = ap.parse_args(argv)
    key = pysecrets.token_urlsafe(32)
    update_secrets_file(args.secrets, {"device_keys": {args.device_id: key}})
    print(f"Device key for {args.device_id} ({args.role}), shown once:")
    print(key)
    print("Paste it into the agent installer when it asks for the device key.")
    print("Restart the running core so it accepts the new key.")


if __name__ == "__main__":
    main()
