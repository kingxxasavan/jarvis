import os
import re
import sys
import time
import tomllib
import types

import pyotp
import pytest
from jarvis_shared.config import Secrets, Settings
from pydantic import SecretStr
from starlette.testclient import TestClient

from jarvis_core.app import create_app
from jarvis_core.auth import hash_password, update_secrets_file, verify_password
from jarvis_core.notices import NoticeBoard

PASSWORD = "correct horse battery"
SEED = pyotp.random_base32()
FACTS = 4321


class Clock:
    def __init__(self):
        self.t = time.time()

    def __call__(self):
        return self.t


CLOCK = Clock()


def totp_code(seed):
    """A valid code for the app's clock; time then moves on one step, so codes never repeat."""
    code = pyotp.TOTP(seed).at(CLOCK.t)
    CLOCK.t += 30
    return code


class FakeStore:
    def fact_count(self):
        return FACTS


class FakeGateway:
    def provider_status(self):
        return {"ollama": "ok"}


def good_code():
    return totp_code(SEED)


def wrong_code_for(seed):
    t = pyotp.TOTP(seed)
    now = int(CLOCK.t)
    near = {t.at(now + o * 30) for o in (-1, 0, 1)}
    return next(c for c in (f"{i:06d}" for i in range(10**6)) if c not in near)


def bad_code():
    return wrong_code_for(SEED)


def login(c, password=PASSWORD, code=None, **kw):
    return c.post("/login", data={"password": password, "code": code or good_code()}, **kw)


@pytest.fixture
def env(tmp_path):
    CLOCK.t = time.time()
    clock, board, restarts = CLOCK, NoticeBoard(), []
    secrets = Secrets(web_password_hash=hash_password(PASSWORD), totp_seed=SecretStr(SEED))
    app = create_app(
        Settings(), secrets, brain=object(), store=FakeStore(), gateway=FakeGateway(),
        notices=board, secrets_path=tmp_path / "secrets.toml",
        setup_token_path=tmp_path / "setup-token", restart=lambda: restarts.append(1), clock=clock,
    )
    kw = dict(base_url="https://testserver", follow_redirects=False)
    with TestClient(app, **kw) as c:
        yield types_ns(client=c, app=app, clock=clock, board=board, tmp=tmp_path, restarts=restarts, kw=kw)


def types_ns(**kw):
    return types.SimpleNamespace(**kw)


@pytest.fixture
def client(env):
    return env.client


def fresh_setup(tmp_path, existing=None):
    """An app with no password set yet."""
    CLOCK.t = time.time()
    clock, board, restarts = CLOCK, NoticeBoard(), []
    secrets_path = tmp_path / "secrets.toml"
    if existing is not None:
        secrets_path.write_text(existing)
    app = create_app(
        Settings(), Secrets(), brain=object(), store=FakeStore(), gateway=FakeGateway(),
        notices=board, secrets_path=secrets_path, setup_token_path=tmp_path / "setup-token",
        restart=lambda: restarts.append(1), clock=clock,
    )
    return app, board, restarts, secrets_path


def test_hash_and_verify_password():
    h = hash_password("a long password!")
    assert h.startswith("$argon2") and verify_password(h, "a long password!")
    assert not verify_password(h, "nope") and not verify_password("garbage", "x")


def test_wrong_totp_code_is_401(client):
    r = login(client, code=bad_code())
    assert r.status_code == 401 and "jarvis_session" not in r.headers.get("set-cookie", "")


def test_wrong_password_is_401_and_message_is_generic(client):
    a = login(client, password="wrong password!!")
    b = login(client, code=bad_code())
    assert a.status_code == b.status_code == 401
    assert a.text == b.text


def test_sixth_failure_is_429_even_with_correct_credentials(client):
    for _ in range(5):
        assert login(client, code=bad_code()).status_code == 401
    assert login(client).status_code == 429


def test_lockout_expires_after_15_minutes(env):
    for _ in range(5):
        login(env.client, code=bad_code())
    assert login(env.client).status_code == 429
    env.clock.t += 15 * 60 + 1
    assert login(env.client).status_code == 303


def test_status_without_session_redirects_to_login(client):
    r = client.get("/status")
    assert r.status_code == 303 and r.headers["location"] == "/login"


def test_login_sets_cookie_with_flags_and_redirects(client):
    r = login(client)
    assert r.status_code == 303 and r.headers["location"] == "/status"
    cookie = r.headers["set-cookie"].lower()
    for flag in ("jarvis_session=", "httponly", "secure", "samesite=strict", "max-age=43200", "path=/"):
        assert flag in cookie


def test_status_renders_health_notices_and_fact_count(env):
    env.board.post("Provider ollama is down, sir.", "error")
    login(env.client)
    r = env.client.get("/status")
    assert r.status_code == 200
    assert str(FACTS) in r.text and "Provider ollama is down, sir." in r.text and "ollama" in r.text


def test_notice_text_is_escaped_on_status(env):
    env.board.post("<script>alert(1)</script>", "error")
    login(env.client)
    assert "<script>alert(1)</script>" not in env.client.get("/status").text


def test_logout_invalidates_session(client):
    login(client)
    token = client.cookies.get("jarvis_session")
    assert client.get("/status").status_code == 200
    assert client.post("/logout").status_code == 303
    client.cookies.set("jarvis_session", token)
    assert client.get("/status").status_code == 303


def test_session_expires_after_12_hours(env):
    login(env.client)
    env.clock.t += 12 * 3600 - 5
    assert env.client.get("/status").status_code == 200
    env.clock.t += 10
    assert env.client.get("/status").status_code == 303


def test_forged_session_cookie_is_rejected(client):
    client.cookies.set("jarvis_session", "not-a-real-token")
    assert client.get("/status").status_code == 303


def test_login_page_renders(client):
    r = client.get("/login")
    assert r.status_code == 200 and 'name="password"' in r.text and 'name="code"' in r.text


def test_successful_login_clears_that_ips_failures(client):
    for _ in range(4):
        login(client, code=bad_code())
    assert login(client).status_code == 303
    for _ in range(4):
        assert login(client, code=bad_code()).status_code == 401


def test_xff_last_entry_used_only_when_peer_is_loopback(env):
    # direct (non-loopback) peer: XFF is ignored, so rotating it does not dodge the lockout
    for i in range(5):
        assert login(env.client, code=bad_code(), headers={"X-Forwarded-For": f"9.9.9.{i}"}).status_code == 401
    assert login(env.client, headers={"X-Forwarded-For": "8.8.8.8"}).status_code == 429
    # behind Caddy (loopback peer): the last entry is the client; earlier ones are spoofable
    with TestClient(env.app, client=("127.0.0.1", 1), **env.kw) as proxy:
        for i in range(5):
            h = {"X-Forwarded-For": f"1.{i}.1.1, 7.7.7.7"}
            assert login(proxy, code=bad_code(), headers=h).status_code == 401
        assert login(proxy, headers={"X-Forwarded-For": "6.6.6.6, 7.7.7.7"}).status_code == 429
        assert login(proxy, headers={"X-Forwarded-For": "7.7.7.7, 5.5.5.5"}).status_code == 303


def test_xff_ipv6_loopback_peer_is_trusted(env):
    with TestClient(env.app, client=("::1", 1), **env.kw) as proxy:
        for _ in range(5):
            login(proxy, code=bad_code(), headers={"X-Forwarded-For": "7.7.7.7"})
        assert login(proxy, headers={"X-Forwarded-For": "7.7.7.7"}).status_code == 429


def test_global_lockout_after_20_failures_from_different_ips(env):
    with TestClient(env.app, client=("127.0.0.1", 1), **env.kw) as proxy:
        for i in range(20):
            r = login(proxy, code=bad_code(), headers={"X-Forwarded-For": f"10.0.0.{i}"})
            assert r.status_code == 401
        assert login(proxy, headers={"X-Forwarded-For": "10.9.9.9"}).status_code == 429
        env.clock.t += 3600 + 1
        assert login(proxy, headers={"X-Forwarded-For": "10.9.9.9"}).status_code == 303


# ---- setup ----------------------------------------------------------------
def test_login_redirects_to_setup_while_no_password(tmp_path):
    app, *_ = fresh_setup(tmp_path)
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as c:
        for r in (c.get("/login"), c.post("/login", data={"password": "x", "code": "1"})):
            assert r.status_code == 303 and r.headers["location"] == "/setup"


def test_setup_is_404_once_a_password_exists(client):
    assert client.get("/setup").status_code == 404
    assert client.post("/setup", data={"token": "x"}).status_code == 404
    assert client.post("/setup/confirm", data={"token": "x", "code": "1"}).status_code == 404


def test_startup_without_password_creates_token_file_and_notice(tmp_path):
    app, board, *_ = fresh_setup(tmp_path)
    tok = tmp_path / "setup-token"
    assert not tok.exists()
    with TestClient(app):
        assert len(tok.read_text().strip()) >= 16
        assert any("not set up yet" in n.text for n in board.recent())
    if sys.platform != "win32":
        assert tok.stat().st_mode & 0o777 == 0o600


def test_startup_with_password_creates_no_token_file(env):
    assert not (env.tmp / "setup-token").exists()


def test_setup_without_or_with_wrong_token_is_403(tmp_path):
    app, *_ = fresh_setup(tmp_path)
    form = {"password": "a" * 12, "password2": "a" * 12}
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as c:
        assert c.get("/setup").status_code == 200
        assert c.post("/setup", data=form).status_code == 403
        assert c.post("/setup", data={**form, "token": "wrong"}).status_code == 403
        assert c.post("/setup/confirm", data={"code": "123456"}).status_code == 403


def test_setup_rejects_short_or_mismatched_password(tmp_path):
    app, *_ = fresh_setup(tmp_path)
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as c:
        token = (tmp_path / "setup-token").read_text().strip()
        short = c.post("/setup", data={"token": token, "password": "short", "password2": "short"})
        mism = c.post("/setup", data={"token": token, "password": "a" * 12, "password2": "b" * 12})
        assert short.status_code == mism.status_code == 400
        assert "otpauth" not in short.text and "otpauth" not in mism.text


def seed_from(html):
    return re.search(r'id="seed">([A-Z2-7]+)<', html).group(1)


def run_setup(c, tmp_path, **extra):
    token = (tmp_path / "setup-token").read_text().strip()
    r = c.post("/setup", data={"token": token, "password": PASSWORD, "password2": PASSWORD, **extra})
    return token, r


def test_full_setup_flow(tmp_path):
    existing = 'ollama_api_key = "old-ollama"\nnvidia_api_key = "keep-nvidia"\n[device_keys]\npc1 = "pc-key"\n'
    app, board, restarts, secrets_path = fresh_setup(tmp_path, existing)
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as c:
        token, r = run_setup(c, tmp_path, ollama_key="new-ollama")
        assert r.status_code == 200 and "<svg" in r.text
        seed = seed_from(r.text)
        assert not secrets_path.read_text().count(seed)  # nothing written before confirmation
        assert restarts == []
        done = c.post("/setup/confirm", data={"token": token, "code": totp_code(seed)})
        assert done.status_code == 200 and "Restarting" in done.text
        assert seed not in done.text
        saved = tomllib.loads(secrets_path.read_text())
        assert verify_password(saved["web_password_hash"], PASSWORD)
        assert saved["totp_seed"] == seed
        assert saved["device_keys"] == {"pc1": "pc-key"}
        assert saved["ollama_api_key"] == "new-ollama" and saved["nvidia_api_key"] == "keep-nvidia"
        assert not (tmp_path / "setup-token").exists()
        assert restarts == [1]
        assert c.get("/setup").status_code == 404  # closed immediately, before the restart
    if sys.platform != "win32":
        assert secrets_path.stat().st_mode & 0o777 == 0o600


def test_bad_confirm_code_keeps_pending_and_writes_nothing(tmp_path):
    app, board, restarts, secrets_path = fresh_setup(tmp_path)
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as c:
        token, r = run_setup(c, tmp_path)
        seed = seed_from(r.text)
        t = pyotp.TOTP(seed)
        wrong = wrong_code_for(seed)
        bad = c.post("/setup/confirm", data={"token": token, "code": wrong})
        assert bad.status_code == 400 and not secrets_path.exists() and restarts == []
        assert (tmp_path / "setup-token").exists()
        good = c.post("/setup/confirm", data={"token": token, "code": totp_code(seed)})
        assert good.status_code == 200 and restarts == [1] and secrets_path.exists()


def test_confirm_without_pending_setup_fails(tmp_path):
    app, *_ , secrets_path = fresh_setup(tmp_path)
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as c:
        token = (tmp_path / "setup-token").read_text().strip()
        r = c.post("/setup/confirm", data={"token": token, "code": "123456"})
        assert r.status_code == 400 and not secrets_path.exists()


def test_hash_and_seed_never_rendered_outside_the_qr_page(tmp_path):
    app, *_ , secrets_path = fresh_setup(tmp_path)
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as c:
        token, r = run_setup(c, tmp_path)
        seed = seed_from(r.text)
        assert "$argon2" not in r.text
        pages = [c.get("/setup"), c.get("/login")]
        done = c.post("/setup/confirm", data={"token": token, "code": totp_code(seed)})
        pages += [done, c.get("/setup"), c.get("/login")]
        h = tomllib.loads(secrets_path.read_text())["web_password_hash"]
        c.post("/login", data={"password": PASSWORD, "code": totp_code(seed)})
        pages += [c.get("/status")]
        for page in pages:
            assert seed not in page.text and h not in page.text and "$argon2" not in page.text


# ---- secrets file and pair ------------------------------------------------
def test_update_secrets_file_merges_device_keys_and_is_mode_600(tmp_path):
    path = tmp_path / "secrets.toml"
    path.write_text('nvidia_api_key = "n"\n[device_keys]\na = "1"\n')
    update_secrets_file(path, {"device_keys": {"b": "2"}, "ollama_api_key": "o"})
    data = tomllib.loads(path.read_text())
    assert data == {"nvidia_api_key": "n", "ollama_api_key": "o", "device_keys": {"a": "1", "b": "2"}}
    if sys.platform != "win32":
        assert path.stat().st_mode & 0o777 == 0o600


def test_update_secrets_file_creates_missing_file(tmp_path):
    path = tmp_path / "new" / "secrets.toml"
    update_secrets_file(path, {"device_keys": {"a": "1"}})
    assert tomllib.loads(path.read_text()) == {"device_keys": {"a": "1"}}


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_secrets_file_mode_600_even_when_it_existed_world_readable(tmp_path):
    path = tmp_path / "secrets.toml"
    path.write_text("")
    os.chmod(path, 0o644)
    update_secrets_file(path, {"ollama_api_key": "o"})
    assert path.stat().st_mode & 0o777 == 0o600


def test_pair_writes_key_and_preserves_others(tmp_path, capsys):
    from jarvis_core import pair

    path = tmp_path / "secrets.toml"
    path.write_text('ollama_api_key = "o"\n[device_keys]\nold = "oldkey"\n')
    pair.main(["pc1", "pc", "--secrets", str(path)])
    out = capsys.readouterr().out
    data = tomllib.loads(path.read_text())
    key = data["device_keys"]["pc1"]
    assert len(key) >= 32 and key in out and out.count(key) == 1
    assert data["device_keys"]["old"] == "oldkey" and data["ollama_api_key"] == "o"
    assert "installer" in out and "restart" in out.lower()


def test_pair_rejects_unknown_role(tmp_path, capsys):
    from jarvis_core import pair

    path = tmp_path / "secrets.toml"
    with pytest.raises(SystemExit) as e:
        pair.main(["x1", "phone", "--secrets", str(path)])
    assert e.value.code != 0 and not path.exists()


# ---- fix round 1 ----------------------------------------------------------
def test_empty_setup_token_file_never_lets_setup_through(tmp_path):
    tok = tmp_path / "setup-token"
    tok.write_text("")
    app, *_ = fresh_setup(tmp_path)
    form = {"password": PASSWORD, "password2": PASSWORD}
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as c:
        assert len(tok.read_text().strip()) >= 16  # regenerated at startup
        tok.write_text("")  # emptied while running
        assert c.post("/setup", data=form).status_code == 403
        assert c.post("/setup/confirm", data={"code": "123456"}).status_code == 403
        assert c.post("/setup", data={**form, "token": ""}).status_code == 403
        assert len(tok.read_text().strip()) >= 16


def test_short_setup_token_file_is_replaced(tmp_path):
    (tmp_path / "setup-token").write_text("abc")
    app, *_ = fresh_setup(tmp_path)
    with TestClient(app):
        assert len((tmp_path / "setup-token").read_text().strip()) >= 16


def test_totp_code_cannot_be_replayed(env):
    code = good_code()
    CLOCK.t -= 30  # same app time as the first use
    assert login(env.client, code=code).status_code == 303
    env.client.post("/logout")
    assert login(env.client, code=code).status_code == 401


def test_replayed_code_counts_as_a_failure(env):
    code = good_code()
    CLOCK.t -= 30
    login(env.client, code=code)
    for _ in range(5):
        assert login(env.client, code=code).status_code == 401
    assert login(env.client).status_code == 429


def test_totp_guard_rejects_same_or_older_step():
    from jarvis_core.auth import TotpGuard

    clock = Clock()
    g = TotpGuard(clock)
    t = pyotp.TOTP(SEED)
    now_code, older = t.at(clock.t), t.at(clock.t - 30)
    assert g.check(SEED, now_code) and not g.check(SEED, now_code)
    assert not g.check(SEED, older)
    clock.t += 30
    assert g.check(SEED, t.at(clock.t))


def test_global_lockout_posts_one_spoken_notice(env):
    with TestClient(env.app, client=("127.0.0.1", 1), **env.kw) as proxy:
        for i in range(20):
            login(proxy, code=bad_code(), headers={"X-Forwarded-For": f"10.0.0.{i}"})
        login(proxy, headers={"X-Forwarded-For": "10.9.9.9"})
    hits = [n for n in env.board.recent() if "hammering the login page" in n.text]
    assert len(hits) == 1 and hits[0].level == "error" and hits[0].speak
    assert hits[0].text == "Someone is hammering the login page, sir. I've locked it for an hour."


def test_secrets_write_fsyncs_file_before_replace(tmp_path, monkeypatch):
    calls = []
    real_fsync, real_replace = os.fsync, os.replace
    monkeypatch.setattr(os, "fsync", lambda fd: (calls.append("fsync"), real_fsync(fd))[1])
    monkeypatch.setattr(os, "replace", lambda a, b: (calls.append("replace"), real_replace(a, b))[1])
    update_secrets_file(tmp_path / "secrets.toml", {"ollama_api_key": "o"})
    assert calls.index("fsync") < calls.index("replace")


def test_health_is_minimal_for_anonymous_remote_peers(env):
    assert env.client.get("/health").json() == {"ok": True}
    login(env.client)
    full = env.client.get("/health").json()
    assert full["facts"] == FACTS and "devices" in full


def test_health_full_for_loopback_but_not_when_proxied(env):
    with TestClient(env.app, client=("127.0.0.1", 1), **env.kw) as local:
        assert "devices" in local.get("/health").json()
        proxied = local.get("/health", headers={"X-Forwarded-For": "8.8.8.8"})
        assert proxied.json() == {"ok": True}


def test_docs_and_openapi_are_off(client):
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404


def test_security_headers(env):
    r = env.client.get("/login")
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["content-security-policy"] == "frame-ancestors 'none'"
    assert env.client.get("/login").headers["cache-control"] == "no-store"
    login(env.client)
    s = env.client.get("/status")
    assert s.headers["cache-control"] == "no-store" and s.headers["x-frame-options"] == "DENY"
