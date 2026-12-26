"""Shared HTTP, MCP, delivery and Orbit behaviour with an isolated provider."""

import json
import runpy

import pytest
from fastapi.testclient import TestClient

import ai_provider
import auth
import config
import delivery
import household
import mcp_server
import storage
from api_models import Article

TERM = "Gschwellti"
ROW = dict(name=TERM, quantity=1, unit="kg")
ORIGIN = "https://rappen.example.org"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(config, "ORIGIN", ORIGIN)
    monkeypatch.setenv("RAPPEN_AUTO", "0")
    monkeypatch.delenv("RAPPEN_MCP_TOKEN", raising=False)
    monkeypatch.setenv("AI_PROVIDER", "openai")
    monkeypatch.setenv("AI_AUTH_MODE", "auto")
    monkeypatch.setenv("AI_BASE_URL", "https://example.com/v1")
    monkeypatch.setenv("AI_API_KEY", "test-private-value")
    monkeypatch.setenv("AI_MODEL", "a")
    monkeypatch.setenv("AI_MODELS", "b")
    monkeypatch.setenv("AI_EMBED_MODEL", "")
    calls = []

    def model(name, system, payload):
        calls.append((name, payload))
        if "queries" in payload:
            return {"terms": ["Kartoffeln" for _ in payload["queries"]]}
        return {
            "items": [
                {"id": q["id"], "same": [i for i, n in enumerate(q["products"]) if "Kartoffeln" in n]}
                for q in payload["items"]
            ]
        }

    monkeypatch.setattr(ai_provider, "chat", model)
    storage.init()
    auth.init()
    storage.save("config", dict(storage.settings(), active="orbit"))
    storage.replace_orbit([dict(ROW, remote="private-orbit-id")])
    storage.store_web(
        "coop",
        [dict(name="Kartoffeln", quantity=1, unit="kg", price=2, url="https://www.coop.ch/de/p/1234567")],
    )
    storage.store_web(
        "migros",
        [
            dict(
                name="Bio Kartoffeln",
                quantity=1,
                unit="kg",
                price=2.2,
                url="https://www.migros.ch/de/product/123456789012",
            )
        ],
    )
    app = runpy.run_path(str(config.ROOT / "app.py"))["app"]
    with TestClient(app, base_url=ORIGIN, headers={"x-rappen": "1", "origin": ORIGIN}) as client:
        assert client.get("/api/household").status_code == 401
        assert client.post("/api/resolve", json={}).status_code == 401
        assert client.post(
            "/api/login",
            json=dict(
                setup_code=(tmp_path / "setup-code").read_text().strip(),
                username="Familie",
                password="nur-als-Beispiel",
            ),
        ).is_success
        yield client, calls


def test_provider_opt_in_and_household(home):
    c, calls = home
    info = c.get("/api/household")
    assert "test-private-value" not in info.text and "namespace" not in info.text
    assert info.json()["provider"]["models"] == ["a", "b"]
    assert c.post("/api/resolve", json={}).json()["status"] == "off"
    assert c.put("/api/household", json={"model": "unknown", "enabled": True}).status_code == 400
    assert c.put("/api/household", json={"max_premium": -1}).status_code == 422
    assert c.put("/api/household", json={"enabled": True, "model": "b"}).is_success
    assert c.get("/api/state").json()["plan"]["count"] == 0
    assert not calls
    assert c.post("/api/resolve", json={}).json()["count"] == 1
    assert calls[0][0] == "b" and "private-orbit-id" not in json.dumps(calls)
    assert c.get("/api/state").json()["plan"]["total"] == 200
    results = c.get("/api/search", params={"q": TERM}).json()
    assert results["total"] == 2
    target = next(o for o in results["results"] if o["shop"] == "migros")
    assert c.post("/api/household/remember", json={"query": TERM, "product_id": target["id"]}).is_success
    plan = c.get("/api/state").json()["plan"]
    assert (plan["premium"], plan["total"]) == (20, 220)
    assert c.put("/api/household", json={"enabled": True, "model": "b", "avoid": ["Bio"]}).is_success
    assert c.get("/api/state").json()["plan"]["total"] == 200
    assert c.get("/api/search", params={"q": "Kartoffeln"}).json()["total"] == 1
    assert (
        c.post("/api/household/remember", json={"query": TERM, "product_id": target["id"]}).status_code == 400
    )
    assert c.post("/api/household/forget", json={}).status_code == 422
    assert c.post("/api/household/forget", json={"query": TERM}).is_success
    assert not c.get("/api/household").json()["memory"]
    assert c.put("/api/household", json={}).is_success
    assert not c.get("/api/state").json()["plan"]["count"]
    assert len(calls) == 2


def test_eligibility_shared_across_chat_and_delivery(home, monkeypatch):
    _, calls = home
    household.save(household.Profile(enabled=True, organic=True))
    assert not mcp_server.shopping_plan(shopping_list="orbit", use_ai=False)["count"]
    assert not calls
    assert mcp_server.shopping_plan(shopping_list="orbit")["total"] == 220
    assert mcp_server.price_comparison(Article(**ROW))["prices"][0]["shop"] == "migros"
    queries = []

    def fetch(shop, terms, postcode):
        queries.append(terms)
        return [
            dict(
                name="Kartoffeln",
                price=2,
                quantity=1,
                unit="kg",
                url="https://www.coop.ch/de/p/1234567"
                if shop == "coop"
                else "https://www.migros.ch/de/product/123456789012",
                postcode=postcode if shop == "migros" else None,
            )
        ]

    monkeypatch.setattr(delivery.catalog, "fetch", fetch)
    result = mcp_server.delivery_comparison("5013", shopping_list="orbit", live=True)
    assert all("Kartoffeln" in q for q in queries) and len(queries) == 2
    assert all(x["subtotal"] == 200 and not x["eligible"] for x in result["online"].values())
    assert "5013" not in json.dumps(calls)
    assert len(calls) == 4
    household.save(household.Profile(enabled=True, avoid=["Kartoffeln"]))
    result = mcp_server.delivery_comparison("5013", shopping_list="orbit")
    assert not result["local"]["count"] and all(not x["count"] for x in result["online"].values())
    assert len(calls) == 4


def test_diagnostic_sends_only_fixed_payload(home, monkeypatch):
    client, calls = home
    url = "/api/household/test-model"
    assert client.post(url, json={"model": "a"}).status_code == 422
    assert client.post(url, json={"model": "a", "confirm": True, "query": "Privat"}).status_code == 422
    assert not calls

    def synthetic(model, system, payload):
        calls.append((model, payload))
        return {"ok": True}

    monkeypatch.setattr(ai_provider, "chat", synthetic)
    assert client.post(url, json={"model": "b", "confirm": True}).json() == {"model": "b"}
    assert calls == [("b", {"test": "API"})]
    assert not household.load().enabled
    client.post("/api/logout")
    assert client.post(url, json={"model": "a", "confirm": True}).status_code == 401
    assert len(calls) == 1


@pytest.mark.parametrize("change", ["legacy", "provider", "url"])
def test_consent_does_not_follow_new_destinations(home, monkeypatch, change):
    c, calls = home
    prefs = {"enabled": True, "swiss": True}
    if change == "legacy":
        storage.save("household_profile", prefs)
    else:
        assert c.put("/api/household", json=prefs).is_success
        if change == "url":
            monkeypatch.setenv("AI_BASE_URL", "https://example.com/team-b/v1")
        else:
            monkeypatch.setenv("AI_PROVIDER", "anthropic")
    info = c.get("/api/household").json()
    assert info["provider"]["needs_consent"]
    assert info["profile"]["swiss"] and not info["profile"]["enabled"]
    assert "_ai_destination" not in info["profile"]
    assert c.post("/api/resolve", json={}).json()["status"] == "off"
    assert not calls
    assert c.put("/api/household", json=prefs).is_success
    assert not c.get("/api/household").json()["provider"]["needs_consent"]
    assert c.post("/api/resolve", json={}).json()["status"] == "ready"


def test_recovered_connection_releases_only_tested_model(home, monkeypatch):
    c, calls = home
    url = "/api/household/test-model"
    original = ai_provider.chat

    def broken(*args):
        raise ai_provider.ProviderError("Dienst nicht erreichbar")

    def recovered(model, system, payload):
        return {"ok": True} if payload == {"test": "API"} else original(model, system, payload)

    monkeypatch.setattr(ai_provider, "chat", broken)
    assert c.put("/api/household", json={"enabled": True}).is_success
    assert c.post("/api/resolve", json={}).json()["status"] == "fallback"
    assert c.post(url, json={"model": "a", "confirm": True}).status_code == 400
    monkeypatch.setattr(ai_provider, "chat", recovered)
    assert c.post(url, json={"model": "b", "confirm": True}).is_success
    assert c.post("/api/resolve", json={}).json()["status"] == "fallback"
    assert not calls
    assert c.post(url, json={"model": "a", "confirm": True}).is_success
    assert c.post("/api/resolve", json={}).json()["status"] == "ready"
