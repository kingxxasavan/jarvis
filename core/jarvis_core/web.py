"""Web routes: login, logout, first-run setup and the status page."""
from __future__ import annotations

import contextlib
import hmac
import os
import secrets as pysecrets
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pyotp
import segno
from fastapi import APIRouter, BackgroundTasks, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from jarvis_shared.config import Secrets
from jinja2 import Environment, FileSystemLoader, select_autoescape
from pydantic import SecretStr

from jarvis_core.auth import (
    SESSION_TTL_S,
    LoginLimiter,
    SessionStore,
    client_ip,
    hash_password,
    update_secrets_file,
    verify_password,
    TotpGuard,
)
from jarvis_core.notices import NoticeBoard

COOKIE = "jarvis_session"
MIN_PASSWORD = 12
MIN_TOKEN = 16
LOCKED_NOTICE = "Someone is hammering the login page, sir. I've locked it for an hour."
NOT_SET_UP = "I'm not set up yet, sir. Open the setup page."
_env = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"),
    autoescape=select_autoescape(["html"]),
)


def render(name: str, status: int = 200, **ctx) -> HTMLResponse:
    return HTMLResponse(_env.get_template(name).render(**ctx), status_code=status)


def ensure_setup_token(path: Path) -> str:
    """The setup token lives in a file only the server's owner can read. A missing, empty or
    short file is replaced with a fresh token (atomically, mode 600)."""
    path = Path(path)
    with contextlib.suppress(OSError):
        current = path.read_text().strip()
        if len(current) >= MIN_TOKEN:
            return current
    path.parent.mkdir(parents=True, exist_ok=True)
    token = pysecrets.token_urlsafe(16)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".")  # created mode 600
    try:
        with os.fdopen(fd, "w") as f:
            f.write(token)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    return token


@dataclass
class _Pending:
    password_hash: str
    seed: str
    keys: dict


def make_router(
    *,
    secrets: Secrets,
    secrets_path: Path,
    setup_token_path: Path,
    restart: Callable[[], None] | None,
    clock: Callable[[], float],
    notices: NoticeBoard,
    sessions: SessionStore,
    health: Callable[[], dict],
) -> APIRouter:
    router = APIRouter()
    limiter, totp = LoginLimiter(clock), TotpGuard(clock)
    state: dict[str, _Pending | None] = {"pending": None}

    def password_set() -> bool:
        return bool(secrets.web_password_hash)

    def token_ok(token: str) -> bool:
        real = ensure_setup_token(setup_token_path)
        if not real or not token:
            return False  # an empty token never matches, not even an empty file
        return hmac.compare_digest(token.encode(), real.encode())

    # ---- login ------------------------------------------------------------
    @router.get("/login")
    async def login_page() -> Response:
        if not password_set():
            return RedirectResponse("/setup", status_code=303)
        return render("login.html")

    @router.post("/login")
    async def login(request: Request, password: str = Form(""), code: str = Form("")) -> Response:
        if not password_set():
            return RedirectResponse("/setup", status_code=303)
        ip = client_ip(request)
        if limiter.locked(ip):
            return render("login.html", 429, error="Too many attempts. Try again later.")
        seed = secrets.totp_seed.get_secret_value() if secrets.totp_seed else None
        pw_ok = verify_password(secrets.web_password_hash, password)
        code_ok = totp.check(seed, code)  # both are always checked
        if not (pw_ok and code_ok):
            limiter.fail(ip)
            if limiter.global_locked():
                notices.post(LOCKED_NOTICE, "error", speak=True)
            return render("login.html", 401, error="Login failed.")
        limiter.clear(ip)
        response = RedirectResponse("/status", status_code=303)
        response.set_cookie(
            COOKIE, sessions.create(), max_age=SESSION_TTL_S, httponly=True,
            secure=True, samesite="strict", path="/",
        )
        return response

    @router.post("/logout")
    async def logout(request: Request) -> Response:
        sessions.delete(request.cookies.get(COOKIE))
        response = RedirectResponse("/login", status_code=303)
        response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
        return response

    # ---- status -----------------------------------------------------------
    @router.get("/status")
    async def status(request: Request) -> Response:
        if not sessions.valid(request.cookies.get(COOKIE)):
            return RedirectResponse("/login", status_code=303)
        return render("status.html", health=health(), notices=notices.recent(20))

    # ---- setup ------------------------------------------------------------
    @router.get("/setup")
    async def setup_page() -> Response:
        if password_set():
            return Response(status_code=404)
        return render("setup.html", stage="form")

    @router.post("/setup")
    async def setup(
        token: str = Form(""),
        password: str = Form(""),
        password2: str = Form(""),
        ollama_key: str = Form(""),
        nvidia_key: str = Form(""),
    ) -> Response:
        if password_set():
            return Response(status_code=404)
        if not token_ok(token):
            return render("setup.html", 403, stage="form", error="Invalid setup token.")
        if len(password) < MIN_PASSWORD:
            return render("setup.html", 400, stage="form",
                          error=f"The password needs at least {MIN_PASSWORD} characters.")
        if password != password2:
            return render("setup.html", 400, stage="form", error="The passwords do not match.")
        keys = {}
        if ollama_key.strip():
            keys["ollama_api_key"] = ollama_key.strip()
        if nvidia_key.strip():
            keys["nvidia_api_key"] = nvidia_key.strip()
        pending = _Pending(hash_password(password), pyotp.random_base32(), keys)
        state["pending"] = pending
        return _qr_page(token, pending)

    @router.post("/setup/confirm")
    async def setup_confirm(
        background: BackgroundTasks, token: str = Form(""), code: str = Form("")
    ) -> Response:
        if password_set():
            return Response(status_code=404)
        if not token_ok(token):
            return render("setup.html", 403, stage="form", error="Invalid setup token.")
        pending = state["pending"]
        if pending is None:
            return render("setup.html", 400, stage="form", error="Start the setup again.")
        if not totp.check(pending.seed, code):
            return _qr_page(token, pending, 400, "That code is not right. Try the next one.")
        update_secrets_file(secrets_path, {
            "web_password_hash": pending.password_hash, "totp_seed": pending.seed, **pending.keys,
        })
        secrets.web_password_hash = pending.password_hash  # closes /setup at once
        secrets.totp_seed = SecretStr(pending.seed)
        state["pending"] = None
        with contextlib.suppress(FileNotFoundError):
            Path(setup_token_path).unlink()
        if restart is not None:
            background.add_task(restart)
        return render("setup.html", stage="done")

    def _qr_page(token: str, pending: _Pending, status: int = 200, error: str | None = None):
        uri = pyotp.TOTP(pending.seed).provisioning_uri(name="owner", issuer_name="Jarvis")
        svg = segno.make(uri, error="m").svg_inline(scale=5, dark="#00e5ff", light="#000000")
        return render("setup.html", status, stage="qr", token=token, seed=pending.seed,
                      qr=svg, error=error)

    return router
