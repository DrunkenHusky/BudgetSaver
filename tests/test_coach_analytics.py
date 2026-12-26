"""Synthetic, isolated receipts exercise the monthly and per-basket coach reports."""

import runpy
from datetime import date

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

import auth
import coach
import config
import household
import prices
import storage

TODAY = date(2026, 1, 17)
JAN = "2026-01"
DEC = "2025-12"
MILK = {"name": "Premium Vollmilch", "quantity": 2, "unit": "l", "price": 6}
PASTA = {"name": "Premium Spaghetti", "quantity": 1, "unit": "kg", "price": 4}


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    for module in (coach, household, config, prices, storage):
        monkeypatch.setattr(module, "today", lambda: TODAY)
    storage.init()
    storage.save("config", {**storage.DEFAULTS, "active": "own"})


def basket(*items, day="2026-01-17", shop="coop", printed=None, kind="receipt"):
    offers = [prices.offer({**row, "observed": day}, shop, kind) for row in items]
    return storage.register(shop, kind, day, offers, receipt_total=printed)


def group(report, category):
    return next(c for c in report["categories"] if c["id"] == category)


def current_milk():
    storage.store_web(
        "coop",
        [
            {
                "name": "Prix Garantie Vollmilch",
                "unit": "l",
                "quantity": 1,
                "price": 1.5,
                "url": "https://example.invalid/milk",
            },
        ],
    )


def test_trend_handles_year_boundary_gaps_and_different_comparison_windows():
    basket(MILK, day="2025-07-31")  # outside the six-month view
    basket(PASTA, day="2025-08-01")
    basket(MILK, day="2025-12-17", printed=601)
    basket(PASTA, day="2025-12-18")
    basket(MILK, day="2026-01-01", kind="flyer")
    basket(PASTA, printed=400)
    report = coach.report(JAN)
    trend = report["trend"]
    assert [r["month"] for r in trend] == ["2025-08", "2025-09", "2025-10", "2025-11", DEC, JAN]
    assert [r["receipts"] for r in trend] == [1, 0, 0, 0, 2, 1]
    assert [r["spent"] for r in trend] == [400, 0, 0, 0, 1000, 400]
    assert [r["incomplete"] for r in trend] == [0, 0, 0, 0, 1, 0]
    assert trend[1]["categories"] == {}
    assert trend[-2]["categories"] == {"dairy": 600, "staples": 400}
    # Trend includes the whole prior month. The comparison ends on the same day as today.
    assert report["previous_end"] == "2025-12-17"
    assert report["stats"]["previous"] == 600
    assert coach.report(DEC)["trend"][-1] == trend[-2]


def test_receipt_filter_scopes_tips_and_stores_but_keeps_month_navigation_and_trend():
    current_milk()
    storage.save("coach_goals", {"total": 50000, "categories": {"dairy": 10000}})
    a = basket(MILK, PASTA, printed=1100)
    b = basket(PASTA, shop="aldi", printed=400)
    c = basket(MILK, shop="migros")  # unknown total is not a discrepancy
    d = basket(PASTA, shop="denner", printed=350)
    all_rows = coach.report(JAN)
    assert all_rows["batch"] is None
    assert all_rows["incomplete"] == 2
    assert all_rows["stats"]["spent"] == 2400
    assert all_rows["stats"]["goal"] == 50000
    assert group(all_rows, "dairy")["goal"] == 10000
    assert {x["id"]: x["printed"] for x in all_rows["baskets"]} == {a: 1100, b: 400, c: None, d: 350}
    single = coach.report(JAN, a)
    assert single["batch"] == a and single["incomplete"] == 1
    assert single["stores"] == {"coop": 1000}
    assert (single["receipts"], single["lines"], single["stats"]["spent"]) == (1, 2, 1000)
    assert single["stats"]["goal"] == 0 and single["weekly"] is None
    assert single["stats"]["previous"] is None and group(single, "dairy")["goal"] == 0
    assert single["baskets"] == all_rows["baskets"] and single["trend"] == all_rows["trend"]
    assert [t["receipt"]["batch"] for t in single["tips"]] == [a]
    assert not coach.report(JAN, b)["tips"]
    assert not coach.report(JAN, c)["incomplete"]
    assert coach.report(JAN, d)["incomplete"] == 1
    with pytest.raises(ValueError):
        coach.report(DEC, a)
    with pytest.raises(ValueError):
        coach.report(JAN, 99999)


def test_category_change_tracks_exact_product_and_shop_across_dates_and_reverts():
    current_milk()
    old = basket(MILK, day="2025-12-05")
    a = basket(MILK, MILK, day="2026-01-03")
    basket(MILK, shop="aldi")
    basket({**MILK, "name": "Andere Vollmilch"})
    first, second = coach.lines(JAN, "dairy", a)
    assert first["id"] != second["id"] and not first["manual"]
    assert set(first) == {"id", "name", "observed", "shop", "unit", "quantity", "cents", "manual"}
    coach.change_category(coach.CategoryChange(line_id=first["id"], category="drinks"))
    new = basket(MILK)
    assert not coach.lines(JAN, "dairy", a)
    assert len(coach.lines(JAN, "drinks", a)) == 2
    assert coach.lines(DEC, "drinks", old)[0]["manual"] is True
    assert coach.lines(JAN, "drinks", new)[0]["manual"] is True
    assert not coach.lines(DEC, "drinks", new)
    assert {(r["shop"], r["name"]) for r in coach.lines(JAN, "dairy")} == {
        ("aldi", MILK["name"]),
        ("coop", "Andere Vollmilch"),
    }
    report = coach.report(JAN)
    assert group(report, "drinks")["lines"] == 3
    assert group(report, "drinks")["potential"] == 300
    assert report["trend"][-2]["categories"] == {"drinks": 600}
    assert report["trend"][-1]["categories"] == {"drinks": 1800, "dairy": 1200}
    assert report["repeats"][0]["category"] == "drinks"
    coach.change_category(coach.CategoryChange(line_id=second["id"], category=""))
    assert not coach.lines(JAN, "drinks")
    assert not coach.lines(DEC, "dairy", old)[0]["manual"]
    assert group(coach.report(JAN), "dairy")["spent"] == 3000


def test_repeats_require_identical_lines_within_a_receipt_and_do_not_multiply_savings():
    current_milk()
    basket({**MILK, "price": 9}, day="2026-01-03")
    a = basket(MILK, MILK, MILK, PASTA, PASTA)
    report = coach.report(JAN)
    assert report["stats"]["spent"] == 3500
    assert [(r["batch"], r["count"], r["cents"]) for r in report["repeats"]] == [(a, 3, 600), (a, 2, 400)]
    dairy = group(report, "dairy")
    assert (dairy["potential"], dairy["swaps"], dairy["lines"]) == (300, 1, 4)
    assert group(report, "staples")["potential"] == 0
    assert report["tips"][0]["receipt"]["batch"] == a


def test_multiple_imports_and_unequal_or_discounted_positions_are_not_repeats():
    basket(MILK)
    basket(MILK)
    basket(MILK, {**MILK, "quantity": 1}, {**MILK, "price": 4}, {**MILK, "unit": "dl"})
    promo = {**PASTA, "promo": True}
    conditional = {**MILK, "condition": "Nur mit Karte"}
    basket(promo, promo, conditional, conditional)
    report = coach.report(JAN)
    assert report["receipts"] == 4 and report["duplicates"][0]["count"] == 2
    assert not report["repeats"]


def test_manual_options_and_seasonal_prices_are_separate_from_comparable_swaps():
    basket(
        {"name": "Marke A Cornichons", "quantity": 300, "unit": "g", "price": 6},
        {"name": "Erdbeeren", "quantity": 500, "unit": "g", "price": 5},
    )
    storage.store_web(
        "coop",
        [
            {
                "name": "Marke B Cornichons",
                "quantity": 300,
                "unit": "g",
                "price": 4,
                "url": "https://example.invalid/pickles",
            },
            {
                "name": "Äpfel",
                "quantity": 500,
                "unit": "g",
                "price": 2,
                "url": "https://example.invalid/apples",
            },
        ],
    )
    report = coach.report(JAN)
    assert sum(c["optional"] for c in report["categories"]) == 200
    assert sum(c["potential"] for c in report["categories"]) == 0
    assert sum(c["swaps"] for c in report["categories"]) == 0
    assert any(t["season"] and t["season"]["comparison"]["difference"] == 300 for t in report["tips"])


def test_reject_invalid_queries_and_exclude_deleted_or_nonreceipt_lines():
    batch = basket(MILK, printed=650)
    line_id = coach.lines(JAN, "dairy")[0]["id"]
    flyer = basket(MILK, kind="flyer")
    with storage.db() as db:
        flyer_line = db.execute("SELECT id FROM prices WHERE batch=?", (flyer,)).fetchone()[0]
        db.execute("DELETE FROM imports WHERE id=?", (batch,))
        assert not db.execute("SELECT * FROM receipt_totals WHERE batch=?", (batch,)).fetchone()
    assert not coach.lines(JAN, "dairy")
    assert not coach.report(JAN)["baskets"]
    for invalid_id in [line_id, flyer_line, 99999]:
        with pytest.raises(ValueError):
            coach.change_category(coach.CategoryChange(line_id=invalid_id, category="produce"))
    for invalid_query in [(JAN, "invented"), ("2026-02", "dairy"), ("invalid", "produce")]:
        with pytest.raises(ValueError):
            coach.lines(*invalid_query)
    with pytest.raises(ValidationError):
        coach.CategoryChange(line_id=line_id, category="invented")


def test_category_endpoints_require_authentication_and_validate_the_selected_receipt(monkeypatch):
    monkeypatch.setattr(config, "ORIGIN", "https://test.invalid")
    auth.init()
    batch = basket(MILK)
    basket(MILK, shop="aldi")
    app = runpy.run_path(str(config.ROOT / "app.py"))["app"]
    url = "/api/coach/lines"
    params = {"month": JAN, "category": "dairy", "batch": batch}
    with TestClient(app, base_url=config.ORIGIN, headers={"X-Rappen": "1", "Origin": config.ORIGIN}) as c:
        assert c.get(url, params=params).status_code == 401
        assert c.put("/api/coach/category", json={"line_id": 1, "category": "drinks"}).status_code == 401
        assert c.get("/api/coach", params={"month": JAN, "batch": batch}).status_code == 401
        login = {
            "username": "Test",
            "password": "SynthetischerTestzugang",
            "setup_code": (config.DATA / "setup-code").read_text().strip(),
        }
        assert c.post("/api/login", json=login).is_success
        assert c.get(url, params={**params, "category": "invented"}).status_code == 400
        assert c.get(url, params={**params, "batch": 0}).status_code == 422
        assert c.get("/api/coach", params={"month": DEC, "batch": batch}).status_code == 400
        (item,) = c.get(url, params=params).json()["items"]
        assert item["shop"] == "coop" and not item["manual"]
        change = {"line_id": item["id"], "category": "drinks"}
        assert c.put("/api/coach/category", json={**change, "shop": "aldi"}).status_code == 422
        assert c.put("/api/coach/category", json={**change, "category": "invented"}).status_code == 422
        assert c.put("/api/coach/category", json=change).is_success
        assert not c.get(url, params=params).json()["items"]
        (manual,) = c.get(url, params={**params, "category": "drinks"}).json()["items"]
        assert manual == {**item, "manual": True}
        assert c.delete(f"/api/imports/{batch}").is_success
        assert c.put("/api/coach/category", json=change).status_code == 400
