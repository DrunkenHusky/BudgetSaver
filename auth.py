"""One shared household, individually revocable accounts and opaque browser sessions."""

import argparse
import getpass
import hashlib
import os
import re
import secrets
import tempfile
import threading
import time
import unicodedata

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import HTTPException, Request, Response

import config
import storage

SHORT = 12 * 3600
REMEMBER = 30 * 24 * 3600
WINDOW = 10 * 60
_HASHER = PasswordHasher(type=Type.ID, memory_cost=65536, time_cost=3, parallelism=2)
# Bound memory use when the web server handles several logins at once.
_HASH_SLOTS = threading.BoundedSemaphore(2)
_DUMMY = _HASHER.hash(secrets.token_urlsafe(32))
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")


def _digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _name(value):
    name = unicodedata.normalize("NFKC", value.strip())
    if not re.fullmatch(r"[^\W_][\w.-]{1,63}", name):
        raise HTTPException(
            400, "Name mit 2–64 Zeichen wählen. Mit Buchstabe oder Zahl beginnen. Erlaubt sind auch . _ -"
        )
    return name


def _password_hash(password):
    if not 12 <= len(password) <= 256 or not password.strip():
        raise HTTPException(400, "Das Passwort muss 12–256 Zeichen lang sein.")
    with _HASH_SLOTS:
        return _HASHER.hash(password)


def _provision(conn):
    """Under BEGIN IMMEDIATE. Keep a stable owner-only code until the first account exists."""
    path = config.DATA / "setup-code"
    if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        path.unlink(missing_ok=True)
        conn.execute("DELETE FROM auth_setup")
        return
    pending = conn.execute("SELECT digest FROM auth_setup").fetchone()
    if pending and not path.is_symlink() and path.is_file():
        path.chmod(0o600)
        code = path.read_text().strip()
        if _TOKEN.fullmatch(code) and secrets.compare_digest(pending[0], _digest(code)):
            return
    code = secrets.token_urlsafe(32)
    with tempfile.NamedTemporaryFile(dir=config.DATA, mode="w", delete=False) as tmp:
        tmp.write(code + "\n")
    try:
        os.replace(tmp.name, path)
        path.chmod(0o600)
    finally:
        if os.path.exists(tmp.name):
            os.unlink(tmp.name)
    conn.execute("INSERT OR REPLACE INTO auth_setup VALUES(1, ?)", (_digest(code),))


def init():
    with storage.db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
            normalized TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions(
            digest TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS auth_setup(id INTEGER PRIMARY KEY CHECK(id=1), digest TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS auth_attempts(
            id INTEGER PRIMARY KEY, account TEXT NOT NULL, peer TEXT NOT NULL, stamp INTEGER NOT NULL);
        """)
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM sessions WHERE expires <= ?", (time.time(),))
        conn.execute("DELETE FROM auth_attempts WHERE stamp <= ?", (time.time() - WINDOW,))
        _provision(conn)


def needs_setup() -> bool:
    with storage.db() as conn:
        return conn.execute("SELECT 1 FROM users LIMIT 1").fetchone() is None


def _reserve(request, account):
    # Only trust the ASGI peer address. Forwarded headers belong to the trusted reverse proxy.
    peer = request.client.host if request and request.client else "local"
    peer, account = _digest(peer), _digest(account)
    now = int(time.time())
    with storage.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM auth_attempts WHERE stamp <= ?", (now - WINDOW,))
        rows = conn.execute(
            "SELECT account,peer,stamp FROM auth_attempts WHERE account=? OR peer=? ORDER BY stamp",
            (account, peer),
        ).fetchall()
        wait = 0
        for field, key, limit in (("account", account, 8), ("peer", peer, 24)):
            stamps = [row["stamp"] for row in rows if row[field] == key]
            if len(stamps) >= limit:
                wait = max(wait, stamps[-limit] + WINDOW - now)
        if wait:
            raise HTTPException(
                429, "Zu viele Versuche. Bitte später erneut versuchen.", headers={"Retry-After": str(wait)}
            )
        return conn.execute(
            "INSERT INTO auth_attempts(account,peer,stamp) VALUES(?,?,?)", (account, peer, now)
        ).lastrowid


def _cookie():
    # Public scheme, even when Synology forwards to the app over plain HTTP.
    secure = config.ORIGIN.lower().startswith("https://")
    return "__Host-rappen" if secure else "rappen", secure


def _session(request):
    token = request.cookies.get(_cookie()[0], "") if request else ""
    return _digest(token) if _TOKEN.fullmatch(token) else None


def current(request: Request) -> str | None:
    digest = _session(request)
    if not digest:
        return None
    with storage.db() as conn:
        row = conn.execute(
            "SELECT name FROM users JOIN sessions ON sessions.user_id=users.id "
            "WHERE digest=? AND expires>?",
            (digest, time.time()),
        ).fetchone()
        return row[0] if row else None


def _issue(conn, response, request, user_id, remember, attempt):
    name, secure = _cookie()
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    conn.execute("DELETE FROM sessions WHERE digest=? OR expires <= ?", (_session(request), now))
    conn.execute(
        "INSERT INTO sessions VALUES(?,?,?)",
        (_digest(token), user_id, now + (REMEMBER if remember else SHORT)),
    )
    conn.execute("DELETE FROM auth_attempts WHERE id=?", (attempt,))
    response.set_cookie(
        name,
        token,
        secure=secure,
        httponly=True,
        samesite="lax",
        path="/",
        max_age=REMEMBER if remember else None,
    )


def logout(request: Request, response: Response) -> None:
    with storage.db() as conn:
        conn.execute("DELETE FROM sessions WHERE digest=?", (_session(request),))
    name, secure = _cookie()
    response.delete_cookie(name, path="/", secure=secure, httponly=True, samesite="lax")


def login(response: Response, username: str, password: str, remember=False, *, request=None) -> str:
    normalized = _name(username).casefold()
    attempt = _reserve(request, normalized)
    with storage.db() as conn:
        user = conn.execute("SELECT * FROM users WHERE normalized=?", (normalized,)).fetchone()
    encoded = user["password_hash"] if user else _DUMMY
    denied = HTTPException(401, "Name oder Passwort stimmt nicht.")
    if len(password) > 256:
        raise denied
    try:
        with _HASH_SLOTS:
            _HASHER.verify(encoded, password)
    except (InvalidHashError, VerificationError):
        raise denied from None
    if not user:
        raise denied
    with storage.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        # Password reset or account removal during the slow verification must win.
        if not conn.execute(
            "SELECT 1 FROM users WHERE id=? AND password_hash=?", (user["id"], encoded)
        ).fetchone():
            raise denied
        if _HASHER.check_needs_rehash(encoded):
            conn.execute(
                "UPDATE users SET password_hash=? WHERE id=?", (_password_hash(password), user["id"])
            )
        _issue(conn, response, request, user["id"], remember, attempt)
    return user["name"]


def _add(conn, name, password):
    if conn.execute("SELECT 1 FROM users WHERE normalized=?", (name.casefold(),)).fetchone():
        raise HTTPException(409, "Dieser Name ist schon vergeben.")
    user_id = conn.execute(
        "INSERT INTO users(name,normalized,password_hash) VALUES(?,?,?)",
        (name, name.casefold(), _password_hash(password)),
    ).lastrowid
    _provision(conn)
    return user_id


def setup(
    response: Response, username: str, password: str, setup_code: str, remember=False, *, request=None
) -> str:
    name = _name(username)
    attempt = _reserve(request, ":setup:")
    with storage.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            raise HTTPException(409, "Der Haushalt ist bereits eingerichtet.")
        pending = conn.execute("SELECT digest FROM auth_setup").fetchone()
        if not pending or not secrets.compare_digest(pending[0], _digest(setup_code.strip())):
            raise HTTPException(403, "Der Einrichtungscode stimmt nicht.")
        user_id = _add(conn, name, password)
        _issue(conn, response, request, user_id, remember, attempt)
    return name


def main(argv=None):
    parser = argparse.ArgumentParser(description="Lokale Zugänge für einen gemeinsamen Rappen-Haushalt.")
    sub = parser.add_subparsers(dest="action", required=True)
    for cmd in ("add", "passwd", "remove"):
        sub.add_parser(cmd).add_argument("name")
    sub.add_parser("list")
    args = parser.parse_args(argv)
    init()
    if args.action == "list":
        with storage.db() as conn:
            for row in conn.execute("SELECT name FROM users ORDER BY normalized"):
                print(row[0])
        return
    try:
        name = _name(args.name)
        if args.action != "remove":
            password = getpass.getpass("Neues Passwort: ")
            if password != getpass.getpass("Passwort wiederholen: "):
                parser.error("Die Passwörter stimmen nicht überein.")
        with storage.db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if args.action == "add":
                _add(conn, name, password)
                return
            user = conn.execute("SELECT id FROM users WHERE normalized=?", (name.casefold(),)).fetchone()
            if not user:
                parser.error("Unbekannter Benutzername.")
            conn.execute("DELETE FROM sessions WHERE user_id=?", (user[0],))
            conn.execute("DELETE FROM auth_attempts WHERE account=?", (_digest(name.casefold()),))
            if args.action == "remove":
                conn.execute("DELETE FROM users WHERE id=?", (user[0],))
                _provision(conn)
            else:
                conn.execute(
                    "UPDATE users SET password_hash=? WHERE id=?", (_password_hash(password), user[0])
                )
    except HTTPException as exc:
        parser.error(exc.detail)


if __name__ == "__main__":
    main()
