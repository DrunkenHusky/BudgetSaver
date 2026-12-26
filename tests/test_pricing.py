"""Deterministic household pricing and persistence checks, no requests or real list data."""

import sqlite3
from datetime import date, datetime, timedelta

import pytest

import config
import prices
import storage

TODAY = date(2026, 3, 29)


@pytest.fixture(autouse=True)
def isolated_household(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(prices, "today", lambda: TODAY)
    monkeypatch.setattr(storage, "today", lambda: TODAY)
    monkeypatch.setattr(storage, "now", lambda: datetime(2026, 3, 29, 12, tzinfo=config.TZ))


def day(offset=0):
    return (TODAY + timedelta(days=offset)).isoformat()


def item(name="Milch", quantity=1, unit="l"):
    return dict(name=name, quantity=quantity, unit=unit)


def raw(price, name="Milch", quantity=1, unit="l", **more):
    return dict(**item(name, quantity, unit), price=price, url="https://example.org/product", **more)


def offer(price, shop="aldi", *, source="web", **more):
    return prices.offer(raw(price, **more), shop, source)


def test_whole_packs_beat_lower_unit_price_for_smaller_purchase():
    bulk = offer(2.10, name="Reis", unit="kg")
    small = offer(0.96, "coop", name="Reis", quantity=400, unit="g")
    result = prices.comparison(item("Reis", 750, "g"), [bulk, small])
    assert [(r["shop"], r["packs"], r["total"], r["per"]) for r in result] == [
        ("coop", 2, 192, 240),
        ("aldi", 1, 210, 210),
    ]


def test_liquid_conversions_and_incompatible_units():
    milk = offer(0.95, quantity=50, unit="cl")
    for quantity, unit in [(1.5, "l"), (15, "dl"), (1500, "ml")]:
        result = prices.price_for(item(quantity=quantity, unit=unit), milk)
        assert (result["packs"], result["total"], result["per"]) == (3, 285, 190)
    assert prices.price_for(item(quantity=1501, unit="ml"), milk)["packs"] == 4
    assert prices.price_for(item(unit="kg"), milk) is None
    assert prices.price_for(item(unit="unknown"), milk) is None


def test_egg_count_cannot_be_inferred_from_the_weight_of_a_carton():
    by_count = offer(3.30, name="Bio Eier", quantity=6, unit="Stück")
    by_weight = offer(4.99, name="Bio Eier", quantity=660, unit="g")
    for name in ("Eier", "Bio Eier"):
        options = prices.comparison(item(name, 10, "Stk"), [by_weight, by_count])
        assert [(o["packs"], o["total"]) for o in options] == [(2, 660)]


def test_swiss_names_and_explicit_product_requirements():
    assert prices.matches("Rüebli", "IP-Suisse Karotten")
    assert prices.matches("Äpfel", "Schweizer Apfel rot")
    assert prices.matches("Milch", "Vollmilch UHT")
    assert not prices.matches("Vollmilch", "Magermilch UHT")
    assert not prices.matches("Bio Vollmilch", "Vollmilch UHT")


def test_ingredients_and_similarly_named_products_are_not_substitutes():
    for requested, listing in [
        ("Butter", "Butter Chicken"),
        ("Butter", "Laugenbrezel mit Butter"),
        ("Tomaten", "Ravioli Tomaten und Mozzarella"),
        ("Tomaten", "Gehackte Tomaten"),
        ("Eier", "Eier Tagliatelle"),
        ("Bananen", "Fruchtsnack Apfel Banane"),
        ("Milch", "Sonnenpflege Milch LSF 30"),
        ("Mehl", "Gipfeli mit Mehl"),
    ]:
        assert not prices.matches(requested, listing), (requested, listing)


def test_centime_rounding_and_rejection_of_unusable_records():
    assert prices.cents("1.005") == 101
    for invalid in [
        {"quantity": 0},
        {"quantity": float("nan")},
        {"unit": "cm"},
        {"price": -1},
        {"price": float("inf")},
        {"name": "   "},
        {"observed": day(1)},
        {"valid_from": day(1), "valid_to": day()},
        {"url": ""},
        {"url": "http://example.org/insecure"},
    ]:
        with pytest.raises(ValueError):
            prices.offer({**raw(1), **invalid}, "aldi")


def test_explicit_dates_are_inclusive_and_undated_promotions_age_faster():
    flyer = offer(0.90, source="flyer", observed=day(-4), valid_from=day(-3), valid_to=day())
    assert prices.status(flyer, TODAY) == "current"
    assert prices.status(flyer, TODAY + timedelta(days=1)) == "expired"
    assert prices.status(offer(1, valid_from=day(1)), TODAY) == "future"
    assert prices.status(offer(1, observed=day(-2)), TODAY) == "current"
    assert prices.status(offer(1, observed=day(-3)), TODAY) == "expired"
    assert prices.status(offer(1, observed=day(-1), promo=True), TODAY) == "expired"
    assert prices.status(offer(1, condition="Lidl Plus"), TODAY) == "conditional"


def test_history_uses_one_daily_low_per_shop_and_excludes_ineligible_prices():
    rows = [
        offer(1.50),
        offer(1.20),
        offer(1, observed=day(-1), source="receipt"),
        offer(0.90, "coop", observed=day(-2), promo=True, valid_to=day(-1)),
        offer(0.20, observed=day(-3)),
        offer(0.30, valid_from=day(1)),
        offer(0.40, condition="Club"),
        offer(0.50, condition="Club", valid_to=day(-1)),
    ]
    result = prices.history(item(), rows, days=3)
    assert [(p["observed"], p["shop"], p["total"]) for p in result["points"]] == [
        (day(-2), "coop", 90),
        (day(-1), "aldi", 100),
        (day(), "aldi", 120),
    ]
    assert result["best"]["total"] == 90
    coop, aldi = result["shops"]
    assert coop["days"] == 1
    assert (aldi["days"], aldi["average"], aldi["last"]["total"]) == (2, 110, 120)


def test_receipts_are_historical_evidence_only_and_never_fill_a_current_gap():
    rows = [
        offer(0.60, "denner", source="receipt", observed=day(-1)),
        offer(0.20, condition="Mit Karte"),
        offer(0.10, valid_from=day(1)),
        offer(0.80, observed=day(-4)),
    ]
    result = prices.plan([item()], rows)
    [row] = result["rows"]
    assert row["best"] is None and not row["alternatives"]
    assert row["past"]["source"] == "receipt" and row["past"]["total"] == 60
    assert result["total"] == result["count"] == 0
    assert not result["groups"] and result["saved"] is None


def basket():
    items = [item(), item("Reis", 1, "kg")]
    rows = [
        offer(1),
        offer(3, name="Reis", unit="kg"),
        offer(2, "coop"),
        offer(1.50, "coop", name="Reis", unit="kg"),
    ]
    return items, rows


def test_optimum_with_two_stores_and_a_fee_has_a_complete_one_store_baseline():
    result = prices.plan(*basket(), limit=2, fee=15)
    assert [row["best"]["shop"] for row in result["rows"]] == ["aldi", "coop"]
    assert (result["subtotal"], result["fee"], result["total"]) == (250, 15, 265)
    assert result["baseline"] == dict(shop="coop", count=2, total=350)
    assert result["saved"] == 85
    assert sum(group["total"] for group in result["groups"]) == result["subtotal"]


def test_fee_break_even_and_shop_limit_favour_one_store():
    for limit, fee in [(2, 100), (2, 105), (1, 0)]:
        result = prices.plan(*basket(), limit=limit, fee=fee)
        assert [group["shop"] for group in result["groups"]] == ["coop"]
        assert result["total"] == 350 and result["fee"] == result["saved"] == 0


def test_partial_bill_is_never_used_as_a_complete_baseline():
    items, rows = basket()
    only_split = [rows[0], rows[-1]]
    full = prices.plan(items, only_split, limit=2)
    assert full["count"] == 2 and full["total"] == 250
    assert full["baseline"] is full["saved"] is None
    partial = prices.plan(items, only_split, limit=1)
    assert partial["count"] == 1 and partial["total"] == 100
    assert partial["saved"] is None and partial["rows"][1]["best"] is None
    assert partial["rows"][1]["alternatives"][0]["shop"] == "coop"


def test_coverage_has_priority_over_a_cheaper_incomplete_shop():
    items, rows = basket()
    full = prices.plan(items, [*rows, offer(0.10, "lidl")], limit=1)
    assert full["count"] == 2 and full["total"] == 350
    assert full["baseline"]["shop"] == "coop"


def test_disabled_store_cannot_be_relabelled_as_a_past_offer():
    restricted = prices.plan([item()], [offer(1, "coop"), offer(2, observed=day(-5))], enabled=["aldi"])
    [row] = restricted["rows"]
    assert not row["best"] and not row["alternatives"]
    assert row["past"]["shop"] == "aldi" and row["past"]["status"] == "expired"


def test_empty_list_has_no_recommended_stops_or_savings():
    result = prices.plan([], [offer(1)])
    assert result["rows"] == result["groups"] == []
    assert result["total"] == result["count"] == 0
    assert result["baseline"] is result["saved"] is None


def test_reopening_storage_preserves_settings_and_does_not_reseed():
    storage.init()
    sample = storage.items("sample")
    prefs = {**storage.settings(), "active": "own", "fee": 150}
    storage.save("config", prefs)
    storage.init()
    assert storage.settings() == prefs
    assert storage.items() == []
    assert sample and storage.items("sample") == sample


def test_daily_web_snapshots_replace_the_same_price_but_keep_history_and_conditions():
    storage.init()
    storage.store_web("aldi", [raw(1.40, observed=day(-1))])
    storage.store_web("aldi", [raw(1.30)])
    storage.store_web("aldi", [raw(1.20), raw(0.95, condition="Club")])
    assert sorted(p["cents"] for p in storage.records()) == [95, 120]
    assert sorted(p["cents"] for p in storage.records(days=2)) == [95, 120, 140]
    assert sorted(p["cents"] for p in storage.records(days=1)) == [95, 120]


def test_failed_crawl_preserves_prices_and_last_success():
    storage.init()
    assert storage.store_web("aldi", [raw(1.50), raw(-1)]) == 1
    with pytest.raises(ValueError):
        storage.store_web("aldi", [raw(0)])
    storage.failure("aldi", "timeout")
    [row] = storage.records()
    assert row["cents"] == 150
    source = next(r for r in storage.overview([row]) if r["shop"] == "aldi")
    assert source["error"] == "timeout" and source["success"] and source["available"] == 1


def test_receipts_and_web_prices_can_coexist_for_the_same_day():
    storage.init()
    storage.store_web("aldi", [raw(1.50)])
    batch = storage.register("aldi", "receipt", day(), [offer(1.10, source="receipt")])
    rows = storage.records()
    assert len(rows) == 2
    assert prices.history(item(), rows)["best"]["batch"] == batch
    assert prices.plan([item()], rows)["total"] == 150


def test_orbit_refresh_preserves_ticks_unless_the_requested_item_changes():
    storage.init()
    milk = dict(**item(), remote="a")
    rice = dict(**item("Reis", 1, "kg"), remote="b")
    storage.replace_orbit([milk, rice])
    with storage.db() as connection:
        connection.execute("UPDATE items SET done=1 WHERE list='orbit'")
    storage.replace_orbit([milk, {**rice, "quantity": 2}])
    assert [(i["name"], i["done"]) for i in storage.items("orbit")] == [("Milch", 1), ("Reis", 0)]
    with pytest.raises(sqlite3.IntegrityError):
        storage.replace_orbit([rice, rice])
    assert [i["quantity"] for i in storage.items("orbit")] == [1, 2]
    storage.replace_orbit([milk])
    assert [i["name"] for i in storage.items("orbit")] == ["Milch"]


def test_shop_planning_uses_the_same_variant_rules_as_individual_comparison():
    articles = [
        item("Lachs", 400, "g"),
        item("Brokkoli", 1, "kg"),
        item("Klopapier", 8, "Stk"),
        item("Bio Eier", 6, "Stk"),
        item("Test ohne Treffer", 1, "Stk"),
    ]
    offers = [
        offer(5, name="Bio Wildlachsfilet", quantity=200, unit="g"),
        offer(1, name="Blätterteig-Minis Lachs und Spinat", quantity=200, unit="g"),
        offer(2, name="Bio Broccoli", unit="kg"),
        offer(1, name="Brokkoli Suppe", unit="kg"),
        offer(4, name="WC-Papier 3-lagig", quantity=8, unit="Stk"),
        offer(1, name="WC Papier", quantity=1, unit="Stk"),
        offer(2, name="WCPapier", quantity=500, unit="g"),
        offer(3, name="Bio Freilandeier", quantity=6, unit="Stk"),
    ]
    result = prices.plan(articles, offers)
    assert result["count"] == 4 and result["total"] == 1900
    for article, row in zip(articles, result["rows"]):
        candidates = prices.comparison(article, offers)
        assert row["best"] == (candidates[0] if candidates else None)
    assert prices.norm("Klopapierhalter") == "klopapierhalter"


def test_plan_history_fallback_agrees_with_daily_winners_at_the_year_boundary():
    rows = [
        offer(0.20, "coop", observed=day(-365)),
        offer(0.50, "coop", observed=day(-364)),
        offer(0.50, "aldi", observed=day(-5)),
        offer(0.10, "denner", condition="Mit Karte", observed=day(-10)),
        offer(0.05, "lidl", valid_from=day(1)),
    ]
    result = prices.plan([item()], rows)
    assert result["rows"][0]["past"] == prices.history(item(), rows, days=365)["best"]
    assert result["rows"][0]["past"]["observed"] == day(-364)


def test_existing_database_backfill_and_out_of_order_web_prices():
    storage.init()
    storage.store_web("aldi", [raw(1.30, observed=day(-1)), raw(1.20), raw(0.80, condition="Club")])
    with storage.db() as conn:
        # Recreate the schema of a previous installation with no product directory.
        conn.executescript(
            "DROP TRIGGER index_web_product; DROP TRIGGER reindex_web_product; DROP TABLE web_products;"
        )
    storage.init()
    storage.store_web("aldi", [raw(0.99, observed=day(-2))])
    assert sorted(o["cents"] for o in storage.records()) == [80, 120]
    assert len(storage.records(days=3, article=item())) == 4
    with storage.db() as conn:
        conn.execute("DELETE FROM prices WHERE observed=? AND condition IS NULL", (day(),))
    assert sorted(o["cents"] for o in storage.records()) == [80, 130]


def test_history_name_filter_keeps_receipts_and_sees_changes_in_another_connection():
    storage.init()
    storage.store_web("aldi", [raw(1.50)])
    storage.register("coop", "receipt", day(), [offer(1.25, "coop", name="Vollmilch", source="receipt")])
    assert len(storage.records(days=1, article=item())) == 2
    assert prices.plan([item()], storage.records())["total"] == 150
    with storage.db() as conn:
        conn.execute("UPDATE prices SET name='Mineralwasser' WHERE source='web'")
    assert [r["source"] for r in storage.records(days=1, article=item())] == ["receipt"]
    assert prices.plan([item()], storage.records())["count"] == 0
    assert prices.plan([item("Mineralwasser")], storage.records())["total"] == 150
