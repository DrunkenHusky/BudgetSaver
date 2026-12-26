"""Household comparison uses anonymous synthetic test prices only."""

import runpy
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

import ai_provider
import coach
import config
import crawler
import documents
import household
import mcp_server
import prices
import storage

DAY = date(2026, 4, 20)
MONTH = "2026-04"


@pytest.fixture(autouse=True)
def home(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA", tmp_path)
    for m in (prices, coach, household, config, storage):
        monkeypatch.setattr(m, "today", lambda: DAY)
    monkeypatch.setenv("RAPPEN_AUTO", "0")
    monkeypatch.setenv("OLLAMA_MODEL", "")
    storage.init()


def line(name="Vollmilch", cents=250, qty=1, unit="l", **extra):
    return dict(name=name, price=cents / 100, unit=unit, quantity=qty, **extra)


def basket(*items, day=DAY):
    return storage.register(
        "aldi",
        "receipt",
        day.isoformat(),
        [prices.offer(dict(x, observed=day.isoformat()), "aldi", "receipt") for x in items],
    )


def web(shop, *items, day=DAY):
    storage.store_web(
        shop,
        [
            dict(x, url=f"https://example.org/{shop}/{i}", observed=day.isoformat())
            for i, x in enumerate(items)
        ],
    )


def store(result, key):
    return next(v for v in result["shops"] if v["shop"] == key)


def test_coverage_partial_checkout_and_pairs():
    first = basket(line(), line("Spaghetti", 300, 500, "g"))
    web("coop", line(cents=175), line("Prix Garantie Spaghetti", 100, 500, "g"))
    web("migros", line("M-Budget Vollmilch", 180), line("Spaghetti", 120, 500, "g"))
    web("denner", line(cents=100))
    market = coach.market_report(MONTH, first)
    strict = market["strict"]
    assert len(strict["shops"]) == 6 and strict["winners"] == ["coop"]
    assert store(strict, "denner")["total"] is None
    assert store(strict, "denner")["subtotal"] == 100 and store(strict, "denner")["paid"] == 250
    assert store(strict, "lidl")["subtotal"] is None and strict["common"] == 0
    assert market["opportunities"] == {"dairy": 150, "staples": 200}
    assert market["private_count"] == 2
    assert market["paid"] == 550
    for s in ("aldi", "lidl", "ottos"):
        web(s, line(cents=200))
    m = mcp_server.receipt_comparison(MONTH, first)
    assert m["strict"]["common"] == 1 and m["strict"]["common_paid"] == 250
    assert store(m["strict"], "coop")["common"] == 175
    assert m["groups"] == 2 and m["amounts"] == "Rappen"


def test_demand_grouping_inside_one_trip_only():
    b = basket(line(qty=500, unit="ml"), line(qty=500, unit="ml"))
    basket(line(qty=500, unit="ml"))
    web("coop", line(cents=170))
    m = coach.market_report(MONTH)
    assert store(m["strict"], "coop")["matched"] == 2
    assert store(m["strict"], "coop")["subtotal"] == 170
    assert store(m["strict"], "coop")["total"] is None
    assert store(coach.market_report(MONTH, b)["strict"], "coop")["total"] == 170


def test_positive_requires_two_shops_and_fair_unit_price():
    basket(line(cents=150))
    web("lidl", line(cents=155))
    assert coach.report()["market"]["good"] == 0
    web("coop", line(cents=190, qty=1.5))
    assert coach.report()["market"]["good"] == 0
    web("coop", line(cents=225, qty=1.5))
    assert coach.report()["market"]["good"] == 1
    web("migros", line(cents=140))
    assert coach.report()["market"]["good"] == 0


def test_manual_switch_kept_out_of_strict_totals_and_counts_repeat_lines():
    article = line("Cornichons", 310, 200, "g")
    basket(article, article)
    web("aldi", article, line("KING'S CROWN Cornichons", 200, 450, "g"))
    web("coop", article)
    m = coach.market_report(MONTH)
    assert m["switches"] == {"staples": 420}
    assert store(m["strict"], "aldi")["total"] == 620
    assert store(m["flexible"], "aldi")["total"] == 200
    assert m["good"] == 0
    assert m["items"][0]["private"]["caution"]
    assert m["items"][0]["private"]["extra"] == 50


@pytest.mark.parametrize(
    "change",
    [
        dict(condition="nur mit Karte"),
        dict(name="Bio Vollmilch"),
        dict(unit="kg"),
        dict(qty=2),
        dict(name="Vollmilch laktosefrei"),
        dict(valid_to="2026-04-19"),
        dict(unit="Stk"),
    ],
)
def test_unsafe_match_is_missing(change):
    basket(line())
    web("coop", line(**change))
    m = coach.market_report(MONTH)
    assert not m["strict"]["covered"] and not m["flexible"]["covered"]


def test_blocked_and_superseded_prices_are_not_used():
    basket(line())
    household.save(household.Profile(avoid=["Demomarke"]))
    web("aldi", line("Demomarke Vollmilch", 110))
    web("coop", line(cents=120), day=DAY - timedelta(days=1))
    web("coop", line(cents=120, condition="Treuekarte"))
    assert not coach.market_report(MONTH)["flexible"]["covered"]


def test_archive_never_backfills_future_or_undated_earlier_prices():
    day = DAY - timedelta(days=10)
    b = basket(line(), day=day)
    web("migros", line(cents=150), day=day)
    web("migros", line(cents=210))
    web("coop", line(cents=180), day=day - timedelta(days=1))
    web("lidl", line(cents=185, valid_to=day.isoformat()), day=day - timedelta(days=1))
    web("ottos", line(cents=50, valid_from=day.isoformat(), valid_to=DAY.isoformat()))
    m = coach.market_report(MONTH, b, historical=True)
    assert store(m["strict"], "migros")["total"] == 150
    assert store(m["strict"], "lidl")["total"] == 185
    assert m["strict"]["complete"] == 2
    assert store(coach.market_report(MONTH)["strict"], "migros")["total"] == 210
    basket(line())
    with pytest.raises(ValueError):
        coach.market_report(MONTH, historical=True)


def test_discount_capture_and_no_double_deduction():
    proposal = documents.extract(
        b"ALDI\n01.04.2026\nVollmilch 1l 3.00 A\nRabatt 50% -1.50 A\nTotal 1.50", "bon.txt", "receipt"
    )
    basket(*proposal["items"])
    m = coach.report()["market"]
    assert m["discounts"] == 150 and m["paid"] == 150
    assert m["switches"] == {}


def test_generic_rotation_keeps_list_terms():
    assert crawler.public_terms(["Zwiebeln"], config.now())[0] == "Zwiebeln"
    assert len(crawler.public_terms([], config.now())) == 24
    assert crawler.public_terms([], config.now()) != crawler.public_terms(
        [], config.now() + timedelta(days=1)
    )
    terms = list(map(str, range(30)))
    assert crawler.public_terms(terms, config.now()) == terms


def test_authentication_ai_opt_in_pagination_and_mcp(monkeypatch):
    service = runpy.run_path(str(config.ROOT / "app.py"))["app"]
    b = basket(line("Fusilli", 480, 500, "g"))
    web("aldi", line("Hörnli", 175, 500, "g"))
    calls = []

    def chat(model, system, payload):
        calls.append(payload)
        return {"pairs": [[1, 1]]}

    monkeypatch.setenv("AI_PROVIDER", "openai")
    monkeypatch.setenv("AI_API_KEY", "test-not-real")
    monkeypatch.setenv("AI_MODEL", "test")
    monkeypatch.setenv("AI_MODELS", "test")
    monkeypatch.setattr(ai_provider, "chat", chat)
    with TestClient(
        service, base_url=config.ORIGIN, headers={"X-Rappen": "1", "Origin": config.ORIGIN}
    ) as client:
        path = "/api/coach/suggestions"
        body = {"month": MONTH, "batch": b, "confirm": True}
        assert client.post(path, json=body).status_code == 401
        assert client.get("/api/coach/archive", params={"month": MONTH, "batch": b}).status_code == 401
        login = {
            "setup_code": (config.DATA / "setup-code").read_text().strip(),
            "username": "Testkonto",
            "password": "private-demo-123",
        }
        client.post("/api/login", json=login).raise_for_status()
        assert client.get("/api/coach/archive", params={"month": MONTH, "batch": b}).is_success
        assert client.post(path, json=body).json()["status"] == "off"
        household.save(household.Profile(enabled=True, model="test"))
        assert client.post(path, json=dict(body, confirm=False)).status_code == 400
        assert client.post(path, json=dict(body, offset=-1)).status_code == 422
        assert client.post(path, json=dict(body, month="2025-07")).status_code == 400
        assert mcp_server.shopping_coach(MONTH, b)["market"]["paid"] == 480
        assert client.get("/api/coach").is_success and not calls
        result = client.post(path, json=body).raise_for_status().json()
        assert result["suggestions"][0]["option"]["saving"] == 305
        assert len(calls) == 1
        assert client.post(path, json=dict(body, offset=12)).json()["status"] == "empty"
        assert len(calls) == 1


def test_incomplete_receipt_has_no_winner_or_full_totals():
    storage.register(
        "aldi",
        "receipt",
        DAY.isoformat(),
        [prices.offer(dict(line(), observed=DAY.isoformat()), "aldi", "receipt")],
        receipt_total=900,
    )
    for shop in ["coop", "migros"]:
        web(shop, line(cents=150))
    m = coach.market_report(MONTH)
    assert m["incomplete"] == 1
    for mode in ("strict", "flexible"):
        assert not m[mode]["winners"] and not m[mode]["complete"]
        assert store(m[mode], "coop")["subtotal"] == 150
        assert store(m[mode], "coop")["total"] is None


@pytest.mark.parametrize("name", ["Eier Bodenhaltung", "Toilettenpapier", "Küchenrollen"])
def test_repeat_unknown_pack_count_does_not_imply_two_pieces(name):
    pack = line(name, 250, 1, "Stk")
    basket(pack, pack)
    web("coop", line(name, 100, 2, "Stk"))
    assert not coach.market_report(MONTH)["flexible"]["covered"]


def test_frozen_qualifier_and_compound_in_sku_check():
    from receipt_catalogue import _agrees

    assert _agrees("TK Rahmspinat", "All Seasons Rahmspinat")
    assert not _agrees("TK Rahmspinat", "Rahmspinat")
    assert _agrees("Bauernschinken", "Bauern-Schinken")
    assert not _agrees("Bio Bauernschinken", "Bauern-Schinken")
