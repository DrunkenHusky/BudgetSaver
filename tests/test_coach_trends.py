"""Isolated historical shopping and offer snapshots. Prices passed to helpers are in CHF."""

from datetime import date, timedelta

import pytest

import coach
import coach_trends
import config
import household
import prices
import storage

DAY = date(2026, 1, 31)
STAMP = DAY.isoformat()
PASTA = "Hausmarke Spaghetti"
PAST = ("2025-10-07", "2025-11-06", "2025-12-03")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    for module in (config, coach, prices, household, storage):
        monkeypatch.setattr(module, "today", lambda: DAY)
    storage.init()
    storage.save("config", {**storage.DEFAULTS, "active": "own"})


def receipt(name=PASTA, qty=500, unit="g", price=2, *, day=STAMP, shop="coop", printed=None, **extra):
    row = prices.offer(
        dict(name=name, quantity=qty, unit=unit, price=price, observed=day, **extra), shop, "receipt"
    )
    return storage.register(shop, "receipt", day, [row], receipt_total=printed)


def snapshot(age, name=PASTA, qty=500, unit="g", price=2, *, promo=False, shop="coop", **extra):
    data = dict(
        name=name,
        quantity=qty,
        unit=unit,
        price=price,
        promo=promo,
        url="https://example.invalid/offer",
        observed=(DAY - timedelta(days=age)).isoformat(),
    )
    storage.store_web(shop, [{**data, **extra}])


def series(name=PASTA, qty=500, unit="g"):
    for age in (65, 39, 16):
        snapshot(age, name, qty, unit)
    for age in (60, 30, 0):
        snapshot(age, name, qty, unit, 1.5, promo=True)


def history(name=PASTA, qty=500, unit="g"):
    for day in PAST:
        receipt(name, qty * 3, unit, 6, day=day)
    return receipt(name, qty, unit)


def report(*, context=None, month="2026-01", batch=None, catalogue=None):
    rows = coach._receipt_lines(date(2025, 1, 1), DAY)
    selected = [r for r in rows if r["observed"].startswith(month) and (not batch or r["batch"] == batch)]
    return coach_trends.analyse(
        selected,
        rows,
        storage.records() if catalogue is None else catalogue,
        DAY,
        context or household.Context(),
    )


def test_family_habits_are_by_purchase_day_and_monthly_quantity_weighted_price():
    for day in PAST:
        receipt(qty=1, unit="kg", price=4, day=day)
    receipt(qty=2, unit="kg", price=15, day="2025-07-01")  # outside six months
    receipt(qty=300, price=2, day="2026-01-06")
    receipt(qty=200, price=1, day="2026-01-06")
    receipt(qty=1, unit="kg", price=4, day="2026-01-08")
    batch = receipt(qty=500, price=3)
    receipt(qty=1, unit="kg", price=11, shop="aldi")
    result = report(batch=batch)
    assert result["months"] == 3
    (habit,) = result["habits"]
    assert habit["month"] == "2026-01" and habit["months"] == 3
    assert habit["shop"] == "coop" and habit["name"] == PASTA
    assert (habit["days"], habit["typical_days"], habit["frequent"]) == (3, 1, True)
    assert (habit["spent"], habit["typical_spent"]) == (1000, 400)
    assert (habit["base"], habit["per"], habit["typical_per"], habit["expensive"]) == ("kg", 500, 400, True)


def test_insufficient_months_and_unconfirmed_quantities_do_not_produce_price_claims():
    for day in PAST[:2]:
        receipt(day=day)
    receipt(day=PAST[-1], printed=950)
    receipt(price=10)
    assert not report()["habits"]
    for day in PAST:
        receipt("Keks", 1, "Stk", 1, day=day)
    receipt("Keks", 1, "Stk", 9)
    assert not report()["habits"]


def test_repeated_upload_in_a_month_is_not_proof_of_a_consumption_change():
    history()
    receipt(price=2)
    series()
    assert report() == {"months": 3, "habits": [], "deals": []}


def test_price_days_and_episodes_use_medians_and_credible_regular_breaks():
    history()
    series()
    for age in (59, 58, 57, 56):
        snapshot(age, price=1.0, promo=True)
    snapshot(30, qty=1, unit="kg", price=3.0, promo=True, url="https://example.invalid/large")
    (sale,) = report()["deals"]
    assert sale["days"] == 10 and sale["episodes"] == 3 and sale["interval_days"] == 30
    assert sale["last"] == DAY.isoformat() and sale["active"] is True
    assert (sale["paid"], sale["target"], sale["regular"], sale["current"]) == (400, 300, 400, 300)
    assert sale["stock"] == {"base": "kg", "pack": 0.5, "packs": 2, "quantity": 1, "price": 300, "months": 3}


@pytest.mark.parametrize(
    "defect",
    [
        "same_sale",
        "no_gap",
        "condition",
        "other_shop",
        "other_title",
        "other_unit",
        "expired",
        "future",
        "tiny_discount",
        "too_old",
    ],
)
def test_unreliable_sale_series_are_ignored(defect):
    receipt()
    for age in (70, 60, 50):
        snapshot(age)
    snapshot(40, price=1, promo=True, valid_to=DAY.isoformat() if defect == "same_sale" else None)
    if defect != "no_gap":
        snapshot(20)
    variants = {
        "condition": {"condition": "Kundenkarte"},
        "other_shop": {"shop": "aldi"},
        "other_title": {"name": "Hausmarke Bio Spaghetti"},
        "other_unit": {"unit": "ml"},
        "expired": {"valid_to": (DAY - timedelta(days=1)).isoformat()},
        "future": {"valid_from": (DAY + timedelta(days=1)).isoformat()},
        "tiny_discount": {"price": 1.95},
    }
    snapshot(180 if defect == "too_old" else 0, promo=True, **{"price": 1, **variants.get(defect, {})})
    assert not report()["deals"]


def test_flyer_is_one_sale_and_receipts_are_never_web_price_evidence():
    receipt()
    for age in (65, 50, 30):
        snapshot(age)
    snapshot(60, price=1, promo=True)
    for age in (26, 25, 24):
        receipt(day=(DAY - timedelta(days=age)).isoformat(), promo=True)
    assert not report()["deals"]
    for age in (14, 7, 2):
        stamp = (DAY - timedelta(days=age)).isoformat()
        raw = dict(name=PASTA, price=1, quantity=500, unit="g", observed=stamp, valid_to=DAY.isoformat())
        storage.register("coop", "flyer", stamp, [prices.offer(raw, "coop", "flyer")])
    (sale,) = report()["deals"]
    assert sale["episodes"] == 2 and sale["interval_days"] is None
    assert sale["active"] and sale["stock"] is None


def test_current_deal_rechecks_conditions_purchase_limits_and_household_exclusions():
    history()
    series()
    context = household.Context(household.Profile(avoid=["Spaghetti"]))
    assert not report(context=context)["deals"]
    offers = storage.records()
    sale = next(r for r in offers if r["source"] == "web")
    assert report(catalogue=[{**sale, "max_packs": 1}])["deals"][0]["stock"]["packs"] == 1
    for invalid in ({"max_packs": 0}, {"condition": "Mit Karte"}, {"observed": "2026-01-30"}):
        (deal,) = report(catalogue=[{**sale, **invalid}])["deals"]
        assert deal["current"] is None and not deal["active"] and deal["stock"] is None
    snapshot(0, price=1.5, promo=True, condition="Nur mit Karte")
    assert not report()["deals"][0]["active"]


def test_stock_is_bounded_by_recent_purchases_across_stores_and_only_for_present_month():
    history()
    series()
    assert report(month="2025-12")["deals"][0]["stock"] is None
    receipt("Andere Spaghetti", 0.5, "kg", shop="migros")
    assert report()["deals"][0]["stock"]["packs"] == 1
    receipt("Andere Spaghetti", 0.5, "kg", shop="denner")
    assert report()["deals"][0]["stock"] is None


@pytest.mark.parametrize(
    "name",
    [
        "Toilettenpapier 3-lagig",
        "WC-Papier 4-lagig",
        "Küchenrollen 2-lagig",
        "Geschirrspültabs",
        "Geschirrspüler All-in-1 Tabs",
    ],
)
def test_countable_household_goods_use_explicit_units_and_identical_specifications(name):
    history(name, 10, "Stk")
    series(name, 10, "Stk")
    (sale,) = report()["deals"]
    assert (sale["base"], sale["target"], sale["regular"]) == ("Stk", 15, 20)
    assert sale["stock"]["quantity"] == 20 and sale["stock"]["price"] == 300
    assert sale["storage_hint"]


@pytest.mark.parametrize(
    "name,qty",
    [
        ("WC-Papier 3-lagig", 1),
        ("WC-Papier", 10),
        ("Feuchtes Toilettenpapier 3-lagig", 10),
        ("Geschirrspültabs", 1),
        ("Haushaltpapier 3-lagig 12 Rollen", 10),
    ],
)
def test_no_piece_comparison_with_unclear_pack_size_or_variant(name, qty):
    history(name, qty, "Stk")
    series(name, qty, "Stk")
    assert not report()["deals"]


@pytest.mark.parametrize(
    "name,unit",
    [("Toilettenpapier 3-lagig", "kg"), ("Geschirrspültabs", "g"), (PASTA, "ml"), ("Pouletbrust", "l")],
)
def test_even_consistent_but_implausible_units_cannot_support_price_claims(name, unit):
    history(name, 10, unit)
    series(name, 10, unit)
    assert not report()["deals"]


@pytest.mark.parametrize(
    "name,hint",
    [
        ("TK Erbsen", "Kühlkette"),
        ("TK Spaghetti", "Kühlkette"),
        ("Pouletbrust", "Verbrauchsdatum"),
        ("Frische Spaghetti", None),
        ("Vollmilch", None),
    ],
)
def test_no_stock_amount_for_fresh_or_frozen_items(name, hint):
    history(name)
    series(name)
    (deal,) = report()["deals"]
    assert deal["stock"] is None
    if hint:
        assert hint in deal["storage_hint"]


def test_monthly_measurements_normalise_liquids_but_do_not_propose_a_stock():
    for day in PAST:
        receipt("Vollmilch", 1, "l", 2, day=day)
    receipt("Vollmilch", 5, "dl", 1.2)
    series("Vollmilch", 1000, "ml")
    result = report()
    (habit,) = result["habits"]
    assert (habit["base"], habit["typical_per"], habit["per"]) == ("l", 200, 240)
    assert habit["expensive"] and not habit["frequent"]
    (sale,) = result["deals"]
    assert (sale["base"], sale["target"], sale["paid"]) == ("l", 150, 240)
    assert sale["stock"] is None


def test_rounding_cannot_push_a_small_price_increase_over_the_threshold():
    for day in PAST:
        receipt("Geschirrspültabs", 20, "Stk", 2.88, day=day)
    receipt("Geschirrspültabs", 20, "Stk", 3.31)  # 14.4 to 16.55 centimes per tab
    assert not report()["habits"]


def test_promotional_flag_does_not_overrule_a_cheaper_regular_pack():
    history()
    series()
    for age in (30, 0):
        snapshot(age, qty=1, unit="kg", price=2.5, url="https://example.invalid/value-pack")
    assert report()["deals"] == []


def test_paper_history_must_match_layer_count_and_explicit_units():
    history("Toilettenpapier 4-lagig", 12, "Stk")
    series("Toilettenpapier 3-lagig", 12, "Stk")
    series("Toilettenpapier 4-lagig", 1, "Stk")
    assert not report()["deals"]


def test_habit_only_repeated_on_separate_days_with_no_sticker_price_inference():
    for day in PAST:
        receipt("Keks", 1, "Stk", price=1, day=day)
    for day in ("2026-01-04", "2026-01-10", "2026-01-26"):
        receipt("Keks", 1, "Stk", price=3, day=day)
    (habit,) = report()["habits"]
    assert habit["frequent"] and not habit["expensive"]
    assert habit["base"] is habit["per"] is habit["typical_per"] is None


def test_stock_requires_three_consecutive_months_and_trustworthy_price_evidence():
    for day in ("2025-09-01", "2025-10-01", "2025-12-01"):
        receipt(qty=3, unit="kg", day=day)
    receipt()
    series()
    (sale,) = report()["deals"]
    assert sale["active"] and sale["stock"] is None


def test_report_only_includes_current_selection_and_does_not_leak_raw_rows():
    history()
    series()
    b = receipt("Vollmilch", 1, "l", 1.50)
    month = coach.report("2026-01")["family"]
    assert month == report()
    assert not coach.report("2026-01", b)["family"]["deals"]
    assert not any(k in month["deals"][0] for k in ("line_id", "batch", "id", "url"))
