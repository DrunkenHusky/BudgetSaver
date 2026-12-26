"""Exercise both MCP transports and Orbit's read-only client without internet or user data."""

import json
import runpy
import sys
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import httpx
import httpx2
import pytest
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.client.streamable_http import streamable_http_client

import config
import crawler
import orbit
import storage

pytestmark = pytest.mark.anyio
MILK = {"name": "Vollmilch", "quantity": 2, "unit": "l"}


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setenv("RAPPEN_AUTO", "0")
    monkeypatch.delenv("ORBIT_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("ORBIT_LIST_ID", raising=False)
    storage.init()


async def call(session, name, **args):
    result = await session.call_tool(name, args)
    assert not result.is_error, result.content
    assert isinstance(result.structured_content, dict)
    return result.structured_content


async def test_stdio_tools_and_comparison(tmp_path):
    for shop, price, days, condition in [
        ("coop", 1.95, 0, None),
        ("aldi", 1.70, 0, None),
        ("lidl", 1.20, 0, "Lidl Plus"),
        ("migros", 1.40, 7, None),
    ]:
        storage.store_web(
            shop,
            [
                dict(
                    MILK,
                    quantity=1,
                    price=price,
                    url=f"https://example.org/{shop}",
                    condition=condition,
                    observed=(config.today() - timedelta(days=days)).isoformat(),
                )
            ],
        )
    # A real child process, pointing at the *same temporary* DB as the web application.
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(config.ROOT / "mcp_server.py")],
        env={
            "RAPPEN_DATA": str(tmp_path),
            "RAPPEN_AUTO": "0",
            "PYTHON_DOTENV_DISABLED": "1",
            "ORBIT_ACCESS_TOKEN": "",
            "RAPPEN_MCP_TOKEN": "",
        },
    )
    async with stdio_client(params) as streams, ClientSession(*streams, read_timeout_seconds=10) as session:
        info = await session.initialize()
        assert info.server_info.name == "Rappen"
        tools = {t.name: t for t in (await session.list_tools()).tools}
        assert set(tools) >= {
            "price_comparison",
            "shopping_plan",
            "delivery_comparison",
            "price_history",
            "price_sources",
            "sync_orbit",
            "refresh_prices",
        }
        assert "article" in tools["price_comparison"].input_schema["required"]
        assert "items" in tools["shopping_plan"].input_schema["properties"]
        data = await call(session, "price_comparison", article=MILK)
        assert [(p["shop"], p["total"]) for p in data["prices"]] == [("aldi", 340), ("coop", 390)]
        assert data["conditional"][0]["condition"] == "Lidl Plus"
        assert "migros" in data["missing"]
        data = await call(session, "price_history", article=MILK, days=14)
        assert data["best"]["shop"] == "migros" and data["best"]["total"] == 280
        data = await call(session, "shopping_plan", items=[MILK, {"name": "Butter"}], max_shops=1)
        assert (data["list"], data["requested"], data["count"], data["total"]) == ("input", 2, 1, 340)
        assert data["amounts"] == "Rappen" and data["groups"][0]["shop"] == "aldi"
        data = await call(session, "delivery_comparison", postcode="5013", items=[MILK])
        assert data["postcode"] == "5013" and data["local"]["total"] == 340
        assert [q["status"] for q in data["online"].values()] == ["empty", "empty"]
        assert (await call(session, "shopping_plan", shopping_list="sample"))["list"] == "sample"
        assert len((await call(session, "price_sources"))["shops"]) == len(config.SHOPS)
        assert "error" in await call(session, "sync_orbit")
        invalid = await session.call_tool("price_comparison", {"article": dict(MILK, quantity=-2)})
        assert invalid.is_error


async def test_http_mcp_auth_and_actions(monkeypatch):
    async def read(token):
        assert token == "fake-access"
        return [dict(MILK, remote="orbit-id")]

    # An isolated instance avoids sharing a single-use MCP session manager with other tests.
    monkeypatch.setenv("RAPPEN_MCP_TOKEN", "unit-test-only")
    server = runpy.run_path(str(config.ROOT / "mcp_server.py"))["server"]
    monkeypatch.setitem(sys.modules, "mcp_server", SimpleNamespace(server=server))
    app = runpy.run_path(str(config.ROOT / "app.py"))["app"]
    monkeypatch.setattr(crawler, "refresh", lambda *, manual: {"coop": 1} if manual else {})
    monkeypatch.setattr(orbit, "read", read)
    async with (
        app.router.lifespan_context(app),
        httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            base_url="http://127.0.0.1:3000",
        ) as http,
    ):
        assert (await http.post("/mcp")).status_code == 401
        http.headers["Authorization"] = "Bearer wrong"
        assert (await http.post("/mcp")).status_code == 401
        http.headers["Authorization"] = "Bearer unit-test-only"
        async with streamable_http_client("http://127.0.0.1:3000/mcp", http_client=http) as streams:
            async with ClientSession(*streams, read_timeout_seconds=10) as session:
                await session.initialize()
                assert (await call(session, "refresh_prices"))["received"] == {"coop": 1}
                assert not (await call(session, "price_sources"))["orbit"]["connected"]
                monkeypatch.setenv("ORBIT_ACCESS_TOKEN", "fake-access")
                assert await call(session, "sync_orbit") == {"count": 1, "items": [MILK]}
                plan = await call(session, "shopping_plan", shopping_list="orbit")
                assert plan["requested"] == 1 and plan["rows"][0]["name"] == "Vollmilch"


@pytest.mark.parametrize("structured", [True, False])
async def test_orbit_read_only_over_mcp(monkeypatch, structured):
    """Only replace HTTP I/O. The real SDK still handles initialization, tools and validation."""
    monkeypatch.setenv("ORBIT_ACCESS_TOKEN", "fake-access")
    monkeypatch.setenv("ORBIT_LIST_ID", "groceries")
    payload = {
        "items": [
            dict(MILK, id="1", unit="Liter", done=False, atHome=False, note="private"),
            dict(id="2", name="Birnen", quantity=None, unit=None),
            dict(id="3", name="Rüebli", quantity=3, unit="Pack"),
            dict(id="4", name="Gurken", done=True),
            dict(id="5", name="Brot", atHome=True),
        ],
        "sums": [],
    }
    calls = []

    def respond(request):
        assert str(request.url) == orbit.RESOURCE
        assert request.headers["authorization"] == "Bearer fake-access"
        if request.method == "GET":
            return httpx2.Response(405)
        assert request.method == "POST"
        rpc = json.loads(request.content)
        method = rpc["method"]
        if method == "notifications/initialized":
            return httpx2.Response(202)
        if method == "initialize":
            result = {
                "protocolVersion": rpc["params"]["protocolVersion"],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "Orbit", "version": "test"},
            }
        elif method == "tools/list":
            result = {"tools": [{"name": "list_shopping_items", "inputSchema": {"type": "object"}}]}
        else:
            assert method == "tools/call"
            calls.append((rpc["params"]["name"], rpc["params"]["arguments"]))
            result = (
                {"content": [], "structuredContent": payload}
                if structured
                else {"content": [{"type": "text", "text": json.dumps(payload)}]}
            )
        return httpx2.Response(200, json={"jsonrpc": "2.0", "id": rpc["id"], "result": result})

    client = httpx2.AsyncClient
    monkeypatch.setattr(
        httpx2, "AsyncClient", lambda **kw: client(transport=httpx2.MockTransport(respond), **kw)
    )
    rows = await orbit.sync()
    assert [(r["name"], r["quantity"], r["unit"]) for r in rows] == [
        ("Vollmilch", 2, "l"),
        ("Birnen", 1, "Stk"),
        ("Rüebli", 3, "Stk"),
    ]
    assert all("note" not in row for row in rows)
    assert orbit.state()["count"] == 3
    with storage.db() as conn:
        conn.execute("UPDATE items SET done=1 WHERE list='orbit'")
    payload["items"] = payload["items"][:2]
    payload["items"][0]["quantity"] = 4
    await orbit.sync()
    assert [(r["quantity"], r["done"]) for r in storage.items("orbit")] == [(4, 0), (1, 1)]
    assert calls == [("list_shopping_items", {"includeDone": False, "listId": "groceries"})] * 2
    payload["items"].clear()
    await orbit.sync()
    assert storage.items("orbit") == []


async def test_failed_sync_keeps_previous_rows(monkeypatch):
    storage.replace_orbit([dict(MILK, remote="abc")])
    with pytest.raises(ValueError):
        await orbit.sync()
    assert orbit.state()["error"]
    assert [i["name"] for i in storage.items("orbit")] == ["Vollmilch"]


async def test_oauth_read_scope_and_browser_binding(monkeypatch):
    requests = []

    def respond(request):
        requests.append(request)
        if str(request.url) == orbit.AUTH + "register":
            assert json.loads(request.content)["scope"].split() == ["orbit:read", "offline_access"]
            return httpx.Response(200, json={"client_id": "demo"})
        assert str(request.url) == orbit.AUTH + "token"
        assert parse_qs(request.content.decode())["resource"] == [orbit.RESOURCE]
        return httpx.Response(200, json={"scope": "orbit:read", "access_token": "fake-access"})

    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(respond), **kw)
    )
    url, state = await orbit.begin()
    params = parse_qs(urlsplit(url).query)
    assert params["code_challenge_method"] == ["S256"] and params["state"] == [state]
    with pytest.raises(ValueError):
        await orbit.complete("fake-code", state, "other-browser")
    assert len(requests) == 1
    await orbit.complete("fake-code", state, state)
    assert await orbit.access() == "fake-access"
    with pytest.raises(ValueError):
        await orbit.complete("fake-code", state, state)
    assert len(requests) == 2
