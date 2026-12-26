"""Cents and exact home-delivery boundaries, independent of live slot availability."""

from datetime import date

import pytest

import shipping


@pytest.mark.parametrize(("shop", "minimum"), [("migros", 9900), ("coop", 9990)])
def test_minimum_applies_to_merchandise_only(shop, minimum):
    rules = shipping.terms(shop)
    assert rules["source"].startswith("https://") and rules["source"] in rules["sources"]
    assert rules["minimum"] == minimum
    for subtotal in (0, minimum - 1):
        q = shipping.quote(shop, subtotal, slot=max(rules["slots"]))
        assert not q["eligible"]
        assert q["shortfall"] == minimum - subtotal
        assert all(q[k] is None for k in ("shipping", "surcharge", "total", "total_min", "total_max"))
    q = shipping.quote(shop, minimum, slot=0)
    assert q["eligible"] and q["shortfall"] == 0 and q["total"] == minimum + 790


@pytest.mark.parametrize(("subtotal", "fee"), [(15999, 790), (16000, 490), (19999, 490), (20000, 0)])
def test_fee_tiers_and_surcharges(subtotal, fee):
    for shop, slots in (("migros", [0, 100, 200]), ("coop", [0, 500])):
        for slot in slots:
            q = shipping.quote(shop, subtotal, slot=slot)
            assert q["shipping"] == fee and q["surcharge"] == slot
            assert q["total"] == q["total_min"] == q["total_max"] == subtotal + fee + slot


def test_coop_regular_delivery_is_an_estimate():
    q = shipping.quote("coop", 9990)
    assert q["total"] == 10780 and q["surcharge"] == 0
    assert any("Schätzung" in n and "prüfen" in n for n in q["notes"])
    assert any("schweiz.blog" in url for url in q["sources"])


def test_migros_without_selected_slot_has_range_even_for_free_base_delivery():
    q = shipping.quote("migros", 20000)
    assert q["shipping"] == 0
    assert q["surcharge"] is q["total"] is None
    assert (q["total_min"], q["total_max"]) == (20000, 20200)
    assert any("Depot" in n for n in q["notes"])
    assert not any("Zuschlag steht" in n for n in shipping.terms("migros")["notes"])


def test_prepaid_pass_waives_fees_but_preserves_minimum():
    assert shipping.quote("migros", 9899, delivery_pass=True)["shortfall"] == 1
    for slot in (None, 0, 100, 200):
        q = shipping.quote("migros", 9900, slot=slot, delivery_pass=True)
        assert q["shipping"] == q["surcharge"] == 0
        assert q["total"] == 9900


def test_welcome_requires_opt_in_and_expires(monkeypatch):
    monkeypatch.setattr(shipping, "today", lambda: date(2026, 12, 31))
    assert shipping.terms("migros")["first_order_available"]
    assert shipping.quote("migros", 9900, slot=0)["shipping"] == 790
    assert not shipping.quote("migros", 9899, first_order=True)["eligible"]
    welcome = shipping.quote("migros", 9900, first_order=True)
    assert welcome["first_order"] and welcome["shipping"] == 0
    assert welcome["total"] is None and (welcome["total_min"], welcome["total_max"]) == (9900, 10100)
    monkeypatch.setattr(shipping, "today", lambda: date(2027, 1, 1))
    expired = shipping.quote("migros", 9900, first_order=True, slot=0)
    assert not expired["first_order_available"] and not expired["first_order"]
    assert expired["total"] == 10690
    assert any("abgelaufen" in note for note in expired["notes"])


def test_unavailable_service_has_no_free_quote():
    q = shipping.quote("aldi", 20000)
    assert not q["available"] and not q["eligible"]
    assert q["minimum"] is q["shipping"] is q["surcharge"] is q["total"] is None


def test_invalid_options_do_not_imply_a_discount():
    for args in ({"slot": 100}, {"slot": False}, {"delivery_pass": True}, {"first_order": True}):
        with pytest.raises(ValueError):
            shipping.quote("coop", 15000, **args)
    for amount in (-1, 99.90, True, "16000"):
        with pytest.raises(ValueError):
            shipping.quote("migros", amount)
    with pytest.raises(ValueError):
        shipping.quote("migros", 15000, slot=500)
    with pytest.raises(ValueError):
        shipping.quote("migros", 15000, delivery_pass=True, first_order=True)
    with pytest.raises(ValueError):
        shipping.quote("other", 15000)
