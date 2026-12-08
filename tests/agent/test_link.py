"""Agent link tests against a real local websockets server speaking the protocol."""
from __future__ import annotations

import asyncio
import contextlib

import pytest
from websockets.asyncio.server import serve

from jarvis_agent.link import Link
from jarvis_shared.protocol import (
    DeviceHello,
    HelloAck,
    Notice,
    Utterance,
    VoiceRole,
    dump,
    parse,
)

LOST = "I've lost the server, sir. Still trying."
BACK = "Back online."
REFUSED = "The server refused my key, sir. Run the installer again."


class FakeCore:
    def __init__(
        self, *, voice_active: bool = True, refuse: bool = False,
        silent: bool = False, kick_code: int | None = None,
    ) -> None:
        self.voice_active = voice_active
        self.refuse = refuse
        self.silent = silent  # never answers the hello
        self.kick_code = kick_code  # closes right after the ack with this code
        self.port = 0
        self.connections = 0
        self.hellos: list[DeviceHello] = []
        self.received: list = []
        self.down = False  # answer 503 instead of upgrading (fast "server down")
        self._server = None
        self._ws = None

    async def start(self) -> None:
        self._server = await serve(
            self._handler, "127.0.0.1", self.port, process_request=self._gate)
        self.port = self._server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        self._server.close()
        await self._server.wait_closed()
        self._ws = None

    def _gate(self, connection, request):
        if self.down:
            return connection.respond(503, "down")
        return None

    async def go_down(self) -> None:
        self.down = True
        if self._ws is not None:
            await self._ws.close(1011)

    async def _handler(self, ws) -> None:
        self.connections += 1
        hello = parse(await ws.recv())
        assert isinstance(hello, DeviceHello)
        self.hellos.append(hello)
        if self.refuse:
            await ws.close(4401, "bad key")
            return
        if self.silent:
            await ws.wait_closed()
            return
        await ws.send(dump(HelloAck(ok=True, voice_active=self.voice_active)))
        if self.kick_code is not None:
            await ws.close(self.kick_code, "replaced")
            return
        self._ws = ws
        async for raw in ws:
            self.received.append(parse(raw))

    async def push(self, msg) -> None:
        await self._ws.send(msg if isinstance(msg, str) else dump(msg))

    async def drop(self) -> None:
        await self._ws.close(1011)

    @property
    def url(self) -> str:
        return f"ws://127.0.0.1:{self.port}"


class FakeTime:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    async def sleep(self, s: float) -> None:
        self.sleeps.append(s)
        self.now += s
        await asyncio.sleep(0.005)  # let real IO progress


async def until(pred, timeout: float = 5.0) -> None:
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while not pred():
        if loop.time() > end:
            raise AssertionError("condition not reached in time")
        await asyncio.sleep(0.005)


@pytest.fixture
async def core():
    c = FakeCore()
    await c.start()
    yield c
    with contextlib.suppress(Exception):
        await c.stop()


@pytest.fixture
def ft() -> FakeTime:
    return FakeTime()


@contextlib.asynccontextmanager
async def running(link: Link):
    task = asyncio.create_task(link.run())
    try:
        yield task
    finally:
        await link.stop()
        await asyncio.wait_for(task, 5)


def make(core: FakeCore, ft: FakeTime, notices: list[str], **kw) -> Link:
    return Link(
        core.url, "pc", "pc", "secret-key", notices.append,
        clock=ft.clock, sleep=ft.sleep, **kw,
    )


async def test_connects_sends_hello_and_delivers_ack(core, ft):
    notices: list[str] = []
    link = make(core, ft, notices)
    async with running(link):
        ack = await asyncio.wait_for(link.inbox.get(), 5)
        assert isinstance(ack, HelloAck) and ack.ok
        assert link.connected and link.voice_active
        assert core.hellos[0].device_id == "pc" and core.hellos[0].key == "secret-key"
        assert await link.send(Utterance(
            device_id="pc", utterance_id="u1", text="hi", wake=True, ended_at=1.0))
        await until(lambda: core.received)
        assert core.received[0].text == "hi"
    assert notices == []
    assert not link.connected


async def test_reconnects_after_server_restart(core, ft):
    link = make(core, ft, [])
    async with running(link):
        await until(lambda: link.connected)
        await core.stop()
        await until(lambda: not link.connected)
        await core.start()
        await until(lambda: link.connected)
        assert core.connections >= 1


async def test_lost_notice_once_during_15s_outage_then_back_online(core, ft):
    notices: list[str] = []
    link = make(core, ft, notices)
    async with running(link):
        await until(lambda: link.connected)
        await core.go_down()
        await until(lambda: ft.now >= 40)  # well past 15 s of fake time
        assert notices == [LOST]
        core.down = False
        await until(lambda: link.connected)
        assert notices == [LOST, BACK]
        # a later healthy period adds nothing
        await asyncio.sleep(0.05)
        assert notices == [LOST, BACK]


async def test_send_while_offline_returns_false(core, ft):
    link = make(core, ft, [])
    msg = Notice(text="x", level="info", speak=False)
    assert await link.send(msg) is False  # never connected
    async with running(link):
        await until(lambda: link.connected)
        await core.go_down()
        await until(lambda: not link.connected)
        assert await link.send(msg) is False
        assert core.received == []


async def test_backoff_sequence_and_reset(core, ft):
    core.down = True
    link = make(core, ft, [], outage_after_s=1e9)
    async with running(link):
        await until(lambda: len(ft.sleeps) >= 6)
        assert ft.sleeps[:6] == [1, 2, 5, 10, 30, 30]
        core.down = False
        await until(lambda: link.connected)
        n = len(ft.sleeps)
        await core.go_down()
        await until(lambda: len(ft.sleeps) >= n + 2)
        assert ft.sleeps[n:n + 2] == [1, 2]  # reset after a successful ack


async def test_refused_key_notice_once_and_60s_retry(ft):
    core = FakeCore(refuse=True)
    await core.start()
    notices: list[str] = []
    link = make(core, ft, notices)
    try:
        async with running(link):
            await until(lambda: len(ft.sleeps) >= 3)
            assert ft.sleeps[:3] == [60, 60, 60]
            assert notices == [REFUSED]  # once, and no "lost the server"
            assert not link.connected
    finally:
        await core.stop()


async def test_voice_active_follows_ack_then_voice_role(ft):
    core = FakeCore(voice_active=False)
    await core.start()
    link = make(core, ft, [])
    try:
        async with running(link):
            await until(lambda: link.connected)
            assert link.voice_active is False
            await core.push(VoiceRole(active=True))
            await until(lambda: link.voice_active)
            await core.push(VoiceRole(active=False))
            await until(lambda: not link.voice_active)
    finally:
        await core.stop()


async def test_malformed_server_message_is_skipped(core, ft):
    link = make(core, ft, [])
    async with running(link):
        await until(lambda: link.connected)
        await core.push("this is not json")
        await core.push('{"type": "nonsense"}')
        await core.push(Notice(text="after", level="info", speak=True))
        got = []
        while not got or not isinstance(got[-1], Notice):
            got.append(await asyncio.wait_for(link.inbox.get(), 5))
        assert got[-1].text == "after"
        assert link.connected and core.connections == 1


async def test_short_blip_produces_no_notices(core, ft):
    notices: list[str] = []
    link = make(core, ft, notices)
    async with running(link):
        await until(lambda: link.connected)
        await core.drop()
        await until(lambda: core.connections == 2 and link.connected)
        assert ft.now < 10
        assert notices == []


async def test_no_hello_ack_times_out_and_retries(ft):
    core = FakeCore(silent=True)
    await core.start()
    link = make(core, ft, [], hello_timeout_s=0.2)
    try:
        async with running(link):
            await until(lambda: core.connections >= 2)
            assert not link.connected
            assert ft.sleeps[0] == 1
    finally:
        await core.stop()


async def test_drop_after_ack_waits_a_second_before_retry(core, ft):
    link = make(core, ft, [])
    async with running(link):
        await until(lambda: link.connected)
        await core.drop()
        await until(lambda: core.connections == 2 and link.connected)
        assert ft.sleeps == [1]


async def test_replaced_by_same_id_backs_off_instead_of_fighting(ft):
    core = FakeCore(kick_code=4409)  # another device with this id took the slot
    await core.start()
    link = make(core, ft, [], outage_after_s=1e9)
    try:
        async with running(link):
            await until(lambda: len(ft.sleeps) >= 4)
            assert ft.sleeps[:4] == [1, 2, 5, 10]
    finally:
        await core.stop()


def test_pc_assumes_the_voice_until_told_and_lenovo_stays_quiet():
    pc = Link("ws://127.0.0.1:9", "pc", "pc", "k" * 20, lambda t: None)
    lenovo = Link("ws://127.0.0.1:9", "lenovo", "lenovo", "k" * 20, lambda t: None)
    assert pc.voice_active is True
    assert lenovo.voice_active is False


async def test_http_status_of_a_failed_attempt_is_logged(core, ft, caplog):
    import logging
    core.down = True  # answers 503 instead of upgrading
    link = make(core, ft, [])
    with caplog.at_level(logging.WARNING):
        async with running(link):
            await until(lambda: any("HTTP 503" in r.getMessage() for r in caplog.records))
    assert any("link attempt failed: InvalidStatus (HTTP 503)" in r.getMessage()
               for r in caplog.records)
    assert link.last_error == "InvalidStatus (HTTP 503)"
