"""The coach only turns confirmed purchases into advice, and advice into rules on explicit request."""

import runpy
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

import ai_provider
import auth
import coach
import config
import household
import matching
import mcp_server
import prices
import savings
import storage

DAY = date(2026, 1, 20)
PREMIUM = "Premium Vollmilch"
CHEAP = "Prix Garantie Vollmilch"
ROW = dict(name=PREMIUM, quantity=2, unit="l")


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setenv("RAPPEN_AUTO", "0")
    for module in (coach, prices, storage, household, config):
        monkeypatch.setattr(module, "today", lambda: DAY)
    for f in ("chat", "embed"):
        monkeypatch.setattr(ai_provider, f, lambda *args: pytest.fail("Coach must not contact a model"))
    storage.init()
    storage.save("config", dict(storage.DEFAULTS, active="own"))
    with storage.db() as db:
        db.execute("INSERT INTO items(list,name,quantity,unit) VALUES ('own',:name,:quantity,:unit)", ROW)
    return tmp_path


def receipt(name=PREMIUM, quantity=2, unit="l", price=6, day=DAY, shop="coop", kind="receipt"):
    o = prices.offer(
        dict(name=name, quantity=quantity, unit=unit, price=price, observed=day.isoformat()), shop, kind
    )
    return storage.register(shop, kind, day.isoformat(), [o])


def offer(name=CHEAP, quantity=1, unit="l", price=1.5, day=DAY, shop="coop", **extra):
    storage.store_web(
        shop,
        [
            dict(
                name=name,
                quantity=quantity,
                unit=unit,
                price=price,
                observed=day.isoformat(),
                url="https://example.com/" + name,
                **extra,
            )
        ],
    )


def plan():
    return prices.plan([ROW], storage.records(), matcher=matching.Matcher([PREMIUM]))["rows"][0]["best"]


def proposal():
    receipt()
    offer()
    offer(PREMIUM, price=3)
    tip = coach.report()["tips"][0]
    assert tip["receipt"]["unit_cost"] == 300 and tip["alternative"]["saving"] == 300
    return coach.Rule(line_id=tip["receipt"]["id"], offer_id=tip["alternative"]["id"], total=300)


def test_explicit_rule_applies_after_confirmation_only_and_is_reversible():
    req = proposal()
    assert not savings.rules() and plan()["total"] == 600
    coach.accept(req)
    assert plan()["total"] == 300 and plan()["match"] == "Sparregel"
    assert coach.report()["next"]["advice"][0]["rule"] == CHEAP
    assert mcp_server.shopping_plan(shopping_list="own", use_ai=False)["total"] == 300
    assert mcp_server.shopping_coach()["tips"][0]["alternative"]["packs"] == 2
    household.save(household.Profile(avoid=["Prix Garantie"]))
    assert plan()["total"] == 600
    household.save(household.Profile())
    savings.forget(req.line_id)
    assert plan()["total"] == 600


def test_rule_rechecks_prices_and_cannot_authorize_a_changed_offer():
    req = proposal()
    with pytest.raises(ValueError):
        coach.accept(req.model_copy(update={"total": 299}))
    coach.accept(req)
    offer(price=1.55)
    assert plan()["total"] == 600
    with pytest.raises(ValueError):
        coach.accept(req)
    offer(price=1.4)
    assert plan()["total"] == 280
    offer(PREMIUM, price=1)
    assert plan()["total"] == 200


def test_savings_rule_never_reuses_conditional_expired_or_other_shop():
    req = proposal()
    coach.accept(req)
    with storage.db() as db:
        db.execute("DELETE FROM prices WHERE name=?", (CHEAP,))
    offer(price=0.9, condition="Karte")
    offer(price=0.7, shop="migros")
    offer(price=0.5, day=DAY - timedelta(days=4))
    assert plan()["total"] == 600
    offer(quantity=3, unit="kg")
    assert plan()["total"] == 600


def test_monthly_comparison_respects_receipt_dates_units_and_categories():
    receipt(day=date(2025, 12, 20), price=4)
    receipt(day=date(2025, 12, 21), price=9)
    receipt(kind="flyer", price=2)
    receipt()
    receipt("Äpfel", 1, "kg", 2)
    storage.save("coach_goals", dict(total=43000, categories={"produce": 3100, "dairy": 620}))
    data = coach.report()
    assert data["stats"]["spent"] == 800 and data["stats"]["previous"] == 400
    assert data["receipts"] == 2 and data["weekly"] == 10000
    groups = {r["id"]: r for r in data["categories"]}
    assert groups["dairy"]["spent"] == 600 and groups["dairy"]["difference"] == 200
    assert groups["produce"]["spent"] == 200 and groups["produce"]["difference"] == -1800
    assert sum(data["stores"].values()) == 800
    assert coach.report("2025-12")["stats"]["spent"] == 1300


def test_no_bons_no_spending_inference():
    storage.save("coach_goals", dict(total=30000, categories={"produce": 3100}))
    data = coach.report()
    assert not data["tips"] and data["stats"]["difference"] is None
    assert all(row["difference"] is None for row in data["categories"])


@pytest.mark.parametrize("month", ["2026-02", "2025-13", "nix", "1900-00", "202601", "0001-01", "2025-2"])
def test_bad_month(month):
    with pytest.raises(ValueError):
        coach.report(month)


@pytest.mark.parametrize(
    "goal",
    [{"total": -20}, {"categories": {"invalid": 10}}, {"total": 1.1}, {"categories": {"meat": True}}],
)
def test_bad_goal(goal):
    with pytest.raises(ValidationError):
        coach.Goals(**goal)


def test_seasonal_swaps_are_distinct_and_reference_today():
    receipt("Erdbeeren", 500, "g", 5.4)
    offer("Äpfel", 500, "g", 1.8)
    offer("Birnen", 1, "kg", 1.6)
    offer("Äpfel", 500, "g", 1.0, shop="migros")
    tip = coach.report()["tips"][0]
    assert tip["season"]["comparison"]["name"] == "Äpfel"
    assert tip["season"]["comparison"]["difference"] == 360
    assert not tip["alternative"]
    household.save(household.Profile(avoid=["Äpfel"]))
    season = coach.report()["tips"][0]["season"]
    assert not season["comparison"] and not any("Äpfel" in x for x in season["alternatives"])


def test_storage_and_frozen_not_flagged():
    receipt("Äpfel", 1, "kg", 3)
    receipt("Erdbeeren tiefgekühlt", 1, "kg", 6)
    assert not coach.report()["tips"]


def test_history_needs_three_prior_days_and_normalizes_units():
    receipt()
    for age in (1, 2):
        offer(PREMIUM, 500, "ml", 1, DAY - timedelta(days=age))
    offer(PREMIUM, 500, "ml", 0.1, DAY - timedelta(days=91))
    offer(PREMIUM, 500, "ml", 0.1, DAY - timedelta(days=3), condition="Ab 4")
    assert not coach.report()["tips"]
    offer(PREMIUM, 1, "l", 2, DAY - timedelta(days=3))
    h = coach.report()["tips"][0]["history"]
    assert h == dict(actual=300, typical=200, days=3, percent=50, base="l")


def test_duplicate_receipts_warn_but_not_silently_discarded():
    receipt()
    receipt()
    offer()
    r = coach.report()
    assert r["duplicates"] == [dict(day=DAY.isoformat(), shop="coop", count=2)]
    assert r["stats"]["spent"] == 1200 and len(r["tips"]) == 1


def test_next_plan_hints_respect_ticks_and_purchases():
    receipt()
    offer(PREMIUM, 1.5, "l", 3)
    row = coach.report()["next"]["advice"][0]
    assert row["extra"] == 1 and row["recent"] == DAY.isoformat()
    with storage.db() as db:
        db.execute("UPDATE items SET done=1")
    assert not coach.report()["next"]["advice"]


def test_protected_endpoints_and_forgetting_source(home, monkeypatch):
    monkeypatch.setattr(config, "ORIGIN", "https://app.example.org")
    auth.init()
    app = runpy.run_path(str(config.ROOT / "app.py"))["app"]
    req = proposal().model_dump()
    with TestClient(
        app, base_url=config.ORIGIN, headers={"X-Rappen": "1", "Origin": config.ORIGIN}
    ) as client:
        assert client.get("/api/coach").status_code == 401
        assert client.post("/api/coach/rules", json=req).status_code == 401
        authdata = dict(
            username="Test", password="test1234567890", setup_code=(home / "setup-code").read_text().strip()
        )
        assert client.post("/api/login", json=authdata).is_success
        assert client.get("/api/coach?month=bad").status_code == 400
        assert client.put("/api/coach/goals", json={"total": 10000}).is_success
        assert client.post("/api/coach/rules", json=req).is_success
        assert client.get("/api/coach").json()["rules"]
        batch = client.get("/api/coach").json()["tips"][0]["receipt"]["batch"]
        assert client.delete(f"/api/imports/{batch}").is_success
        assert not savings.rules() and not coach.report()["receipts"]
        assert client.post("/api/coach/rules", json=req).status_code == 409


def test_saved_rule_does_not_justify_an_extra_trip_at_a_loss():
    req = proposal()
    coach.accept(req)
    offer(PREMIUM, price=1.60, shop="migros")
    offer("Äpfel", 1, "kg", 2, shop="migros")
    rows = [ROW, dict(name="Äpfel", quantity=1, unit="kg")]
    m = matching.Matcher([PREMIUM, "Äpfel"])
    result = prices.plan(rows, storage.records(), fee=100, matcher=m)
    assert result["total"] == 520 and [g["shop"] for g in result["groups"]] == ["migros"]
    assert prices.plan(rows, storage.records(), fee=0, matcher=m)["total"] == 500
