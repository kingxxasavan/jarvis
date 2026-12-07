"""The agent's SSH tunnel to the server: the command, restarts with growing waits, stop."""
from __future__ import annotations

import asyncio
import logging
import sys

from jarvis_agent.config import TunnelSettings
from jarvis_agent.tunnel import Tunnel, _spawn, ssh_command

T = TunnelSettings(host="162.35.187.227")


class FakeStderr:
    def __init__(self, lines: list[bytes]):
        self._lines = list(lines)

    async def readline(self) -> bytes:
        return self._lines.pop(0) if self._lines else b""


class FakeProc:
    """Exits at once (after its stderr lines), or runs until terminated when hold=True."""

    def __init__(self, lines=(), code=255, hold=False, on_exit=None):
        self.stderr = FakeStderr(list(lines))
        self.returncode = None
        self.terminated = False
        self._code, self._done, self._on_exit = code, asyncio.Event(), on_exit
        if not hold:
            self._done.set()

    async def wait(self) -> int:
        await self._done.wait()
        if self.returncode is None and self._on_exit:
            self._on_exit()
        self.returncode = self._code
        return self._code

    def terminate(self) -> None:
        self.terminated = True
        self._done.set()

    kill = terminate


def run_until(tunnel: Tunnel, sleeps: list, count: int):
    """Fake sleep: records each wait and stops the tunnel after `count` of them."""
    async def sleep(s):
        sleeps.append(s)
        if len(sleeps) >= count:
            await tunnel.stop()
    return sleep


def test_ssh_command_has_the_forward_and_safety_options():
    assert ssh_command(T) == [
        "ssh", "-N", "-T", "-o", "BatchMode=yes", "-o", "ExitOnForwardFailure=yes",
        "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3",
        "-o", "StrictHostKeyChecking=accept-new", "-o", "IdentitiesOnly=yes",
        "-i", "agent.ssh_key", "-p", "22", "-L", "127.0.0.1:18765:127.0.0.1:8765",
        "jarvistunnel@162.35.187.227",
    ]
    other = TunnelSettings(host="example.org", port=2222, user="t", key="k", local_port=1, remote_port=2)
    argv = ssh_command(other, ssh="C:/ssh.exe")
    assert argv[0] == "C:/ssh.exe" and argv[-1] == "t@example.org"
    assert argv[argv.index("-p") + 1] == "2222" and argv[argv.index("-L") + 1] == "127.0.0.1:1:127.0.0.1:2"


def test_tunnel_restarts_with_growing_waits_and_logs_why(caplog):
    sleeps: list = []
    procs: list = []

    async def spawn(argv):
        procs.append(argv)
        return FakeProc([b"Permission denied (publickey).\r\n"])

    async def go():
        t = Tunnel(T, spawn=spawn, clock=lambda: 0.0)
        t._sleep = run_until(t, sleeps, 6)
        await asyncio.wait_for(t.run(), 5)

    with caplog.at_level(logging.INFO, logger="jarvis_agent.tunnel"):
        asyncio.run(go())
    assert sleeps == [1, 2, 5, 10, 30, 30]
    assert len(procs) == 6 and procs[0] == ssh_command(T)
    assert "Permission denied (publickey)." in caplog.text  # he can see why in agent.log
    assert "\r" not in caplog.text


def test_long_run_resets_the_wait():
    sleeps: list = []
    now = [0.0]
    runs = iter([0, 0, 70, 0, 0])

    async def spawn(argv):
        d = next(runs)
        return FakeProc(on_exit=lambda: now.__setitem__(0, now[0] + d))

    async def go():
        t = Tunnel(T, spawn=spawn, clock=lambda: now[0])
        t._sleep = run_until(t, sleeps, 5)
        await asyncio.wait_for(t.run(), 5)

    asyncio.run(go())
    assert sleeps == [1, 2, 1, 2, 5]  # the 70 s run counts as a good one


def test_ssh_missing_is_retried_not_fatal(caplog):
    sleeps: list = []

    async def spawn(argv):
        raise FileNotFoundError(argv[0])

    async def go():
        t = Tunnel(T, spawn=spawn, clock=lambda: 0.0)
        t._sleep = run_until(t, sleeps, 3)
        await asyncio.wait_for(t.run(), 5)

    with caplog.at_level(logging.INFO, logger="jarvis_agent.tunnel"):
        asyncio.run(go())
    assert sleeps == [1, 2, 5]
    assert "ssh" in caplog.text.lower() and "not found" in caplog.text.lower()


def test_stop_kills_the_child():
    proc = FakeProc(hold=True)
    sleeps: list = []

    async def spawn(argv):
        return proc

    async def go():
        t = Tunnel(T, spawn=spawn, clock=lambda: 0.0)
        t._sleep = run_until(t, sleeps, 99)
        task = asyncio.create_task(t.run())
        for _ in range(50):
            await asyncio.sleep(0)
        assert not task.done()
        await t.stop()
        await asyncio.wait_for(task, 2)

    asyncio.run(go())
    assert proc.terminated and sleeps == []  # stopped: no restart wait


def test_cancel_kills_the_child_too():
    proc = FakeProc(hold=True)

    async def spawn(argv):
        return proc

    async def go():
        t = Tunnel(T, spawn=spawn, clock=lambda: 0.0)
        task = asyncio.create_task(t.run())
        for _ in range(50):
            await asyncio.sleep(0)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(go())
    assert proc.terminated  # no ssh left running after the agent quits


def test_default_spawn_pipes_stderr_only():
    async def go():
        p = await _spawn([sys.executable, "-c",
                          "import sys; print('out'); sys.stderr.write('oops\\n'); sys.exit(3)"])
        line = await p.stderr.readline()
        return line, await p.wait()

    line, code = asyncio.run(go())
    assert line.strip() == b"oops" and code == 3
