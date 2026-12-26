"""Orbit MCP. Public OAuth client with PKCE. No access to the chat app's grant."""

import asyncio
import base64
import hashlib
import json
import os
import secrets
import time
from urllib.parse import urlencode

import httpx
import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

import storage
from config import ORIGIN, now
from prices import unit_name

SERVER = "https://app.orbitplaner.com"
AUTH = SERVER + "/api/auth/oauth2/"
RESOURCE = SERVER + "/mcp"
REDIRECT = ORIGIN + "/api/orbit/callback"
SCOPE = "orbit:read offline_access"
lock = asyncio.Lock()


def state():
    return dict(
        connected=bool(storage.settings("orbit_tokens") or os.getenv("ORBIT_ACCESS_TOKEN")),
        **(storage.settings("orbit_status") or {}),
    )


async def begin():
    client = storage.settings("orbit_client") or {}
    if client.get("redirect") != REDIRECT:
        async with httpx.AsyncClient(timeout=15) as http:
            r = await http.post(
                AUTH + "register",
                json=dict(
                    client_name="Rappen",
                    redirect_uris=[REDIRECT],
                    token_endpoint_auth_method="none",
                    grant_types=["authorization_code", "refresh_token"],
                    response_types=["code"],
                    scope=SCOPE,
                ),
            )
            r.raise_for_status()
            client = {"client_id": r.json()["client_id"], "redirect": REDIRECT}
            storage.save("orbit_client", client)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    csrf = secrets.token_urlsafe()
    storage.save("oauth", dict(verifier=verifier, csrf=csrf, until=time.time() + 600))
    return AUTH + "authorize?" + urlencode(
        dict(
            client_id=client["client_id"],
            redirect_uri=REDIRECT,
            scope=SCOPE,
            resource=RESOURCE,
            response_type="code",
            code_challenge_method="S256",
            code_challenge=challenge,
            state=csrf,
        )
    ), csrf


async def exchange(**params):
    async with httpx.AsyncClient(timeout=15) as http:
        response = await http.post(
            AUTH + "token",
            data=dict(**params, resource=RESOURCE, client_id=storage.settings("orbit_client")["client_id"]),
        )
        response.raise_for_status()
        raw = response.json()
        if "orbit:write" in raw.get("scope", "").split():
            raise ValueError("Leserechte erwartet")
        storage.save(
            "orbit_tokens",
            dict(
                access=raw["access_token"],
                expires=time.time() + int(raw.get("expires_in", 600)),
                refresh=raw.get("refresh_token") or params.get("refresh_token"),
            ),
        )
        return raw["access_token"]


async def complete(code, csrf, browser):
    pending = storage.settings("oauth")
    if not (
        pending
        and csrf
        and browser
        and pending["until"] >= time.time()
        and secrets.compare_digest(csrf, browser)
        and secrets.compare_digest(csrf, pending["csrf"])
    ):
        raise ValueError("Ungültiger oder abgelaufener Anmeldevorgang")
    storage.save("oauth", None)
    await exchange(
        grant_type="authorization_code", code=code, redirect_uri=REDIRECT, code_verifier=pending["verifier"]
    )


async def access():
    creds = storage.settings("orbit_tokens")
    if creds:
        if creds["expires"] > time.time() + 60:
            return creds["access"]
        if creds.get("refresh"):
            return await exchange(grant_type="refresh_token", refresh_token=creds["refresh"])
    if os.getenv("ORBIT_ACCESS_TOKEN"):
        return os.getenv("ORBIT_ACCESS_TOKEN")
    raise ValueError("Bitte Orbit verbinden.")


def unpack(raw):
    rows = []
    for x in raw["items"]:
        if x.get("done") or x.get("atHome") or not x.get("name", "").strip():
            continue
        unit = unit_name(x.get("unit"))
        if unit in ("pack", "packung", "packungen"):
            unit = "Stk"
        qty = float(x.get("quantity") or 1)
        if not 0 < qty <= 100000:
            raise ValueError("Orbit-Menge ungültig")
        rows.append(dict(name=x["name"].strip()[:120], quantity=qty, unit=unit[:20], remote=x["id"]))
    return rows


async def read(token):
    async with httpx2.AsyncClient(headers={"Authorization": "Bearer " + token}, timeout=20) as http:
        async with streamable_http_client(RESOURCE, http_client=http) as streams:
            async with ClientSession(streams[0], streams[1]) as session:
                await session.initialize()
                args = {"includeDone": False}
                if os.getenv("ORBIT_LIST_ID"):
                    args["listId"] = os.getenv("ORBIT_LIST_ID")
                result = await session.call_tool("list_shopping_items", args)
                if result.is_error:
                    raise ValueError("Orbit verweigert den Listenabruf.")
                data = result.structured_content or json.loads(result.content[0].text)
                return unpack(data)


async def sync():
    async with lock:
        try:
            async with asyncio.timeout(45):
                rows = await read(await access())
            storage.replace_orbit(rows)
            storage.save("orbit_status", dict(last=now().isoformat(timespec="seconds"), count=len(rows)))
            return rows
        except Exception:
            current = storage.settings("orbit_status") or {}
            storage.save(
                "orbit_status", {**current, "error": "Synchronisierung fehlgeschlagen. Verbindung prüfen."}
            )
            raise


async def disconnect():
    async with lock:
        creds = storage.settings("orbit_tokens")
        if creds:
            async with httpx.AsyncClient(timeout=10) as http:
                try:
                    await http.post(
                        AUTH + "revoke",
                        data={
                            "token": creds["refresh"] or creds["access"],
                            "client_id": storage.settings("orbit_client")["client_id"],
                        },
                    )
                except httpx.HTTPError:
                    pass
        for key in ["orbit_tokens", "orbit_status", "oauth"]:
            storage.save(key, None)
        storage.replace_orbit([])
        prefs = storage.settings()
        if prefs["active"] == "orbit":
            storage.save("config", dict(prefs, active="own"))
