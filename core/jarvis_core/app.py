"""The core server: /health and the device WebSocket."""
from __future__ import annotations

import asyncio
import contextlib
import hmac
import logging
import time
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, WebSocket
from jarvis_shared import protocol as p
from jarvis_shared.config import Secrets, Settings
from jarvis_shared.redact import redact
from starlette.websockets import WebSocketDisconnect

from jarvis_core.auth import LOOPBACK, SessionStore, client_ip
from jarvis_core.brain import Brain
from jarvis_core.devices import DeviceHub
from jarvis_core.llm import Gateway
from jarvis_core.memory.pack_import import import_pack
from jarvis_core.memory.retrieve import warm_embeddings
from jarvis_core.memory.store import MemoryStore
from jarvis_core.notices import NoticeBoard
from jarvis_core.tools import ToolRegistry, register_core_tools
from jarvis_core.web import COOKIE, NOT_SET_UP, ensure_setup_token, make_router

log = logging.getLogger(__name__)
PERSONA = Path(__file__).parent / "persona.md"
MIN_DEVICE_KEY = 16  # also rejects empty keys and the secrets.example.toml placeholder
CLOSE_BAD_HELLO, CLOSE_BAD_KEY, CLOSE_REPLACED = 4400, 4401, 4409
NO_PACK = "I don't have your memory pack yet, sir."


def create_app(
    settings: Settings,
    secrets: Secrets,
    *,
    brain=None,
    store=None,
    gateway=None,
    notices: NoticeBoard | None = None,
    hello_timeout_s: float = 10.0,
    secrets_path: Path = Path("secrets.toml"),
    setup_token_path: Path | None = None,
    restart: Callable[[], None] | None = None,
    clock: Callable[[], float] = time.time,
) -> FastAPI:
    notices = notices or NoticeBoard()
    built_gateway, built_store = gateway is None, store is None
    if gateway is None:
        gateway = Gateway(settings, secrets, notices)
    if store is None:
        store = MemoryStore(Path(settings.memory.db_path))
    if brain is None:
        registry = ToolRegistry()
        register_core_tools(registry, store, gateway)
        brain = Brain(gateway, store, registry, persona_path=PERSONA)
    hub = DeviceHub(brain)
    if setup_token_path is None:
        setup_token_path = Path(settings.memory.db_path).parent / "setup-token"
    notice_queue = notices.subscribe()

    async def pump_notices() -> None:
        while True:
            await hub.deliver_notice(await notice_queue.get())

    async def startup_work() -> asyncio.Task | None:
        if settings.server.web and not secrets.web_password_hash:
            try:
                ensure_setup_token(setup_token_path)
                notices.post(NOT_SET_UP, "warn", speak=True)
            except OSError as exc:
                notices.post(f"Setup token could not be created: {redact(str(exc))}", "error", speak=True)
        if built_store and not (Path(settings.memory.pack_dir) / "pack.json").exists():
            notices.post(NO_PACK, "warn")  # not in git; the installer copies it over
        elif built_store:
            try:
                import_pack(store, Path(settings.memory.pack_dir))
            except Exception as exc:
                notices.post(f"Memory pack import failed: {redact(str(exc))}", "error", speak=True)
        if built_gateway:
            try:
                await gateway.validate()
            except Exception as exc:
                notices.post(f"Model check failed: {redact(str(exc))}", "error", speak=True)
        if not (built_gateway and built_store):
            return None

        async def warm() -> None:
            try:
                await warm_embeddings(store, gateway)
            except Exception as exc:
                notices.post(f"Memory embedding warm-up failed: {redact(str(exc))}", "warn", speak=True)

        return asyncio.create_task(warm())

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        pump = asyncio.create_task(pump_notices())
        warm_task = await startup_work()
        try:
            yield
        finally:
            for t in (pump, warm_task):
                if t is not None:
                    t.cancel()
                    with contextlib.suppress(asyncio.CancelledError, Exception):
                        await t
            await hub.shutdown()
            if built_gateway:
                await gateway.aclose()

    sessions = SessionStore(clock)
    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.hub, app.state.notices = hub, notices

    def health_data() -> dict:
        status = getattr(gateway, "provider_status", None)
        count = getattr(store, "fact_count", None)
        return {
            "providers": status() if status else {},
            "facts": count() if count else 0,
            "devices": hub.snapshot(),
            "voice": hub.voice_role(),
        }

    @app.get("/health")
    async def health(request: Request) -> dict:
        if client_ip(request) in LOOPBACK or sessions.valid(request.cookies.get(COOKIE)):
            return health_data()
        return {"ok": True}

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        if path in ("/status", "/login") or path.startswith("/setup"):
            response.headers["Cache-Control"] = "no-store"
        if response.headers.get("content-type", "").startswith("text/html"):
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
        return response

    if settings.server.web:
        app.include_router(make_router(
            secrets=secrets, secrets_path=secrets_path, setup_token_path=setup_token_path,
            restart=restart, clock=clock, notices=notices, sessions=sessions, health=health_data,
        ))

    @app.websocket("/ws/device")
    async def device_ws(ws: WebSocket) -> None:
        await ws.accept()
        try:
            raw = await asyncio.wait_for(_receive_text(ws), hello_timeout_s)
            hello = p.parse(raw) if raw is not None else None
            if not isinstance(hello, p.DeviceHello):
                raise p.ProtocolError("expected hello")
        except (TimeoutError, p.ProtocolError, WebSocketDisconnect):
            await _close(ws, CLOSE_BAD_HELLO)
            return
        expected = secrets.device_keys.get(hello.device_id)
        real = expected.get_secret_value() if expected is not None else ""
        if (
            expected is None
            or len(real) < MIN_DEVICE_KEY
            or len(hello.key) < MIN_DEVICE_KEY
            or not hmac.compare_digest(hello.key.encode(), real.encode())
        ):
            log.info("rejected device %r", hello.device_id)
            await _close(ws, CLOSE_BAD_KEY)
            return
        device_id = hello.device_id
        previous, replaced = hub.register(device_id, hello.role, ws)
        try:
            await hub.send(device_id, p.HelloAck(ok=True, voice_active=hub.voice_owner() == device_id))
            await hub.attach(device_id, previous, replaced)
            while True:
                raw = await _receive_text(ws)
                try:
                    if raw is None:
                        raise p.ProtocolError("binary frame")
                    msg = p.parse(raw)
                except p.ProtocolError as exc:
                    log.warning("bad message from %s: %s", device_id, exc)
                    continue
                if isinstance(msg, p.Utterance):
                    await hub.on_utterance(device_id, ws, msg)
                elif isinstance(msg, p.Interrupt):
                    await hub.on_interrupt(ws, msg)
        except WebSocketDisconnect:
            pass
        finally:
            await hub.unregister(device_id, ws)

    return app


async def _receive_text(ws: WebSocket) -> str | None:
    """Next text frame; None for a binary frame; WebSocketDisconnect when the peer is gone."""
    message = await ws.receive()
    if message["type"] == "websocket.disconnect":
        raise WebSocketDisconnect(message.get("code", 1000))
    return message.get("text")


async def _close(ws: WebSocket, code: int) -> None:
    with contextlib.suppress(Exception):
        await ws.close(code=code)
