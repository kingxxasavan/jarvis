"""Keeps an SSH tunnel open to the server: 127.0.0.1:local_port here reaches the core there.

ssh runs with no console window. Its error lines go to the log, and when it ends it is
started again after 1, 2, 5, 10, then every 30 s (back to 1 s after a run of a minute).
"""
from __future__ import annotations

import asyncio
import logging
import subprocess
import sys
import time

from jarvis_agent.config import TunnelSettings

log = logging.getLogger(__name__)

WAITS_S = (1, 2, 5, 10, 30)
GOOD_RUN_S = 60  # a run this long counts as working: the next wait starts at 1 s again


def ssh_command(t: TunnelSettings, ssh: str = "ssh") -> list[str]:
    return [
        ssh, "-N", "-T", "-o", "BatchMode=yes", "-o", "ExitOnForwardFailure=yes",
        "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3",
        "-o", "StrictHostKeyChecking=accept-new", "-o", "IdentitiesOnly=yes",
        "-i", t.key, "-p", str(t.port), "-L", f"127.0.0.1:{t.local_port}:127.0.0.1:{t.remote_port}",
        f"{t.user}@{t.host}",
    ]


async def _spawn(argv: list[str]):
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    return await asyncio.create_subprocess_exec(
        *argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        creationflags=flags,
    )


class Tunnel:
    def __init__(self, settings: TunnelSettings, *, spawn=None, sleep=asyncio.sleep,
                 clock=time.monotonic):
        self._argv = ssh_command(settings)
        self._where = f"{settings.user}@{settings.host}:{settings.port}"
        self._spawn = spawn or _spawn
        self._sleep = sleep
        self._clock = clock
        self._proc = None
        self._stopping = False

    async def run(self) -> None:
        fails = 0
        try:
            while not self._stopping:
                started = self._clock()
                await self._once()
                if self._stopping:
                    break
                if self._clock() - started >= GOOD_RUN_S:
                    fails = 0
                wait = WAITS_S[min(fails, len(WAITS_S) - 1)]
                fails += 1
                log.info("tunnel: trying again in %s s", wait)
                await self._sleep(wait)
        finally:
            self._end_child()

    async def _once(self) -> None:
        try:
            self._proc = await self._spawn(self._argv)
        except FileNotFoundError:
            log.warning("tunnel: ssh not found. Windows needs its OpenSSH client (Settings, "
                        "Optional features).")
            return
        except OSError as exc:
            log.warning("tunnel: ssh could not start: %s", exc)
            return
        log.info("tunnel: ssh to %s started", self._where)
        while line := await self._proc.stderr.readline():
            text = line.decode("utf-8", "replace").strip()
            if text:
                log.warning("tunnel: ssh: %s", text)
        code = await self._proc.wait()
        if not self._stopping:
            log.warning("tunnel: ssh ended (exit %s)", code)

    def _end_child(self) -> None:
        if self._proc is not None and self._proc.returncode is None:
            try:
                self._proc.terminate()
            except ProcessLookupError:
                pass

    async def stop(self) -> None:
        self._stopping = True
        self._end_child()
