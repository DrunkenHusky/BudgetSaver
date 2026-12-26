"""Account, first-run, session and reverse-proxy checks with an isolated household."""

from concurrent.futures import ThreadPoolExecutor
from http.cookies import SimpleCookie
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, Request, Response
from fastapi.testclient import TestClient

import auth
import config
import storage

PASSWORD = "nur zum lokalen Test"
USERNAME = "Hüsli.1"
URL = "https://haushalt.example.org"


@pytest.fixture(autouse=True)
def household(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(config, "ORIGIN", URL)
    monkeypatch.setenv("RAPPEN_AUTO", "0")
    monkeypatch.delenv("RAPPEN_MCP_TOKEN", raising=False)
    storage.init()
    auth.init()
    return tmp_path / "setup-code"


def request(response=None, address="192.0.2.17"):
    headers = []
    if response is not None:
        pair = response.headers["set-cookie"].split(";", 1)[0]
        headers = [(b"cookie", pair.encode())]
    return Request({"type": "http", "client": (address, 4000), "scheme": "http", "headers": headers})


def test_first_account_token_and_password(household):
    assert auth.needs_setup()
    assert household.stat().st_mode & 0o777 == 0o600
    code = household.read_text().strip()
    assert len(code) >= 32
    auth.init()
    assert household.read_text().strip() == code
    for args, status in [
        ((USERNAME, PASSWORD, "wrong"), 403),
        (("bad name", PASSWORD, code), 400),
        ((USERNAME, "short", code), 400),
    ]:
        with pytest.raises(HTTPException) as exc:
            auth.setup(Response(), *args)
        assert exc.value.status_code == status
        assert auth.needs_setup()
    response = Response()
    assert auth.setup(response, USERNAME, PASSWORD, code) == USERNAME
    assert not auth.needs_setup() and not household.exists()
    auth.init()
    assert not household.exists()
    with pytest.raises(HTTPException) as exc:
        auth.setup(Response(), "Second", PASSWORD, code)
    assert exc.value.status_code == 409
    token = SimpleCookie(response.headers["set-cookie"])["__Host-rappen"].value
    with storage.db() as conn:
        encoded = conn.execute("SELECT password_hash FROM users").fetchone()[0]
        assert encoded.startswith("$argon2id$") and PASSWORD not in encoded
        assert conn.execute("SELECT digest FROM sessions").fetchone()[0] != token
        assert conn.execute("SELECT COUNT(*) FROM auth_setup").fetchone()[0] == 0


def test_concurrent_first_run(household):
    code = household.read_text().strip()

    def claim(name):
        try:
            auth.setup(Response(), name, PASSWORD, code)
            return 200
        except HTTPException as exc:
            return exc.status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(claim, ["Alice", "Bob"])) == [200, 409]
    assert not household.exists()


@pytest.mark.parametrize(("remember", "ttl"), [(True, 30 * 86400), (False, 12 * 3600)])
def test_absolute_expiry_and_cookie_flags(household, remember, ttl, monkeypatch):
    start = 1780000000
    moment = start
    monkeypatch.setattr(auth, "time", SimpleNamespace(time=lambda: moment))
    response = Response()
    auth.setup(response, USERNAME, PASSWORD, household.read_text(), remember, request=request())
    cookie = SimpleCookie(response.headers["set-cookie"])["__Host-rappen"]
    assert cookie["secure"] and cookie["httponly"]
    assert cookie["path"] == "/" and not cookie["domain"]
    assert cookie["samesite"].lower() == "lax"
    assert cookie["max-age"] == (str(ttl) if remember else "")
    if not remember:
        assert not cookie["expires"]
    moment = start + ttl - 1
    assert auth.current(request(response)) == USERNAME
    moment += 1
    assert auth.current(request(response)) is None


def test_rotation_and_logout(household, monkeypatch):
    monkeypatch.setattr(config, "ORIGIN", "http://127.0.0.1:3000")
    original = Response()
    auth.setup(original, USERNAME, PASSWORD, household.read_text())
    assert "secure" not in original.headers["set-cookie"].lower()
    renewed = Response()
    assert auth.login(renewed, USERNAME.upper(), PASSWORD, True, request=request(original)) == USERNAME
    assert auth.current(request(original)) is None
    assert auth.current(request(renewed)) == USERNAME
    cleared = Response()
    auth.logout(request(renewed), cleared)
    assert "Max-Age=0" in cleared.headers["set-cookie"]
    assert auth.current(request(renewed)) is None


def test_cli_account_management_and_session_revocation(household, monkeypatch, capsys):
    old_code = household.read_text()
    monkeypatch.setattr(auth.getpass, "getpass", lambda prompt: PASSWORD)
    auth.main(["add", "Lisa"])
    assert not household.exists()
    auth.main(["add", "Max"])
    with pytest.raises(SystemExit):
        auth.main(["add", "MAX"])
    auth.main(["list"])
    assert capsys.readouterr().out.splitlines() == ["Lisa", "Max"]
    lisa, max_ = Response(), Response()
    auth.login(lisa, "Lisa", PASSWORD)
    auth.login(max_, "Max", PASSWORD)
    monkeypatch.setattr(auth.getpass, "getpass", lambda prompt: PASSWORD + "2")
    auth.main(["passwd", "Lisa"])
    assert auth.current(request(lisa)) is None
    assert auth.current(request(max_)) == "Max"
    with pytest.raises(HTTPException):
        auth.login(Response(), "Lisa", PASSWORD)
    auth.login(lisa, "Lisa", PASSWORD + "2")
    auth.main(["remove", "Lisa"])
    assert auth.current(request(lisa)) is None
    assert not household.exists()
    auth.main(["remove", "Max"])
    assert auth.current(request(max_)) is None
    assert auth.needs_setup() and household.read_text() != old_code


def test_generic_failures_and_persistent_rate_limit(household, monkeypatch):
    moment = 1780000000
    monkeypatch.setattr(auth, "time", SimpleNamespace(time=lambda: moment))
    auth.setup(Response(), USERNAME, PASSWORD, household.read_text())
    messages = []
    for name in ("Unknown", USERNAME):
        with pytest.raises(HTTPException) as exc:
            auth.login(Response(), name, "incorrect", request=request())
        assert exc.value.status_code == 401
        messages.append(exc.value.detail)
    assert messages[0] == messages[1]
    for i in range(7):
        with pytest.raises(HTTPException) as exc:
            auth.login(Response(), USERNAME, "incorrect", request=request(address=f"192.0.2.{i}"))
        assert exc.value.status_code == 401
    auth.init()
    with pytest.raises(HTTPException) as exc:
        auth.login(Response(), USERNAME.lower(), PASSWORD)
    assert exc.value.status_code == 429
    assert int(exc.value.headers["Retry-After"]) == 600
    moment += 600
    assert auth.login(Response(), USERNAME, PASSWORD) == USERNAME


def test_api_authentication_and_origin(household):
    # Import the app after choosing its public origin and disabling scheduled jobs.
    import runpy

    app = runpy.run_path(str(config.ROOT / "app.py"))["app"]
    with TestClient(app, base_url=URL) as client:
        assert client.get("/api/state").status_code == 401
        assert client.get("/api/session").json() == {"setup": True, "username": None}
        data = {
            "username": USERNAME,
            "password": PASSWORD,
            "setup_code": household.read_text().strip(),
            "remember": True,
        }
        assert client.post("/api/login", json=data).status_code == 403
        client.headers["x-rappen"] = "1"
        assert (
            client.post(
                "/api/login", json=data, headers={"Origin": "https://other.example.org"}
            ).status_code
            == 403
        )
        response = client.post("/api/login", json=data, headers={"Origin": URL})
        assert response.status_code == 200 and response.json()["username"] == USERNAME
        assert response.headers["cache-control"] == "no-store"
        assert client.get("/api/state").status_code == 200
        assert client.get("/api/session").json() == {"setup": False, "username": USERNAME}
        assert client.post("/api/logout").status_code == 200
        assert client.get("/api/state").status_code == 401
