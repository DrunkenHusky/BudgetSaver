"""Manual choices use fictional brands, amounts and public-site fixtures."""

from datetime import date

import pytest

import coach_options
import household
import prices


@pytest.fixture
def context(monkeypatch):
    monkeypatch.setattr(prices, "today", lambda: date(2026, 1, 5))
    monkeypatch.setattr(household, "memory", list)
    return household.Context(household.Profile(avoid=["Gesperrt"]))


def item(name, quantity=250, unit="g", price=5, *, offer_id=None, **extra):
    data = {
        "name": name,
        "quantity": quantity,
        "unit": unit,
        "price": price,
        "url": f"https://example.org/item/{offer_id}",
    }
    row = prices.offer(data, "coop", "web" if offer_id else "receipt")
    return dict(row, id=offer_id, **extra)


@pytest.mark.parametrize("quantity,unit", [(2, "l"), (2000, "ml"), (200, "cl")])
def test_beer_uses_per_container_volume_and_whole_line_cost(context, quantity, unit):
    row = item("Alpen Bier alkoholfrei", quantity, unit, 8)
    other = item("Hügel Alkoholfreies Bier", 50, "cl", 1.15, offer_id=1)
    option = coach_options.candidate(row, [other], context)
    assert (option["packs"], option["total"], option["saving"]) == (4, 460, 340)
    assert all(option[k] == other[k] for k in ("id", "name", "quantity", "unit", "url", "shop"))
    assert "alkoholfrei" in option["caution"] and "500 ml" in option["caution"]
    assert "caution" not in other and "packs" not in row


def test_cheapest_complete_quantity_can_require_more_than_one_jar(context):
    row = item("Marke A Cornichons", 0.3, "kg", 10)
    large = item("Marke B Cornichons", 550, "g", 4, offer_id=1)
    cheap = item("Marke C Cornichons", 100, "g", 1.50, offer_id=2)
    option = coach_options.candidate(row, [cheap, large], context)
    assert (option["id"], option["saving"]) == (1, 600)
    assert "Abtropfgewicht" in option["caution"] and "250 g mehr" in option["caution"]
    assert coach_options.candidate(row, [dict(large, quantity=601)], context) is None
    assert coach_options.candidate(row, [dict(large, quantity=600)], context)


def test_salami_names_differ_and_overbuy_is_disclosed(context):
    row = item("Frisch Salami Nostrano", quantity=100)
    one = item("Frisch Salami Tipo Milano", quantity=120, price=2, offer_id=4)
    option = coach_options.candidate(row, [one], context)
    assert option["saving"] == 300
    assert "sorte" in option["caution"].lower()
    assert "20 g mehr" in option["caution"]


@pytest.mark.parametrize(
    "name,other",
    [
        ("Alkoholfrei", "Marke Bier alkoholfrei"),
        ("Bier alkoholfrei", "Marke Bier"),
        ("Bier alkoholfrei", "Marke Radler Bier alkoholfrei"),
        ("Bier alkoholfrei", "Bier 0.0% alkoholfrei"),
        ("Bier alkoholfrei", "Marke Panaché alkoholfrei"),
        ("Bier alkoholfrei", "Marke alkoholfreier Wein"),
        ("Glutenfreies Bier alkoholfrei", "Marke Bier alkoholfrei"),
        ("Bio Salami", "Haus Salami"),
        ("Schweizer Salami", "Haus Salami"),
        ("Salami", "TK Salami"),
        ("Rind Salami", "Haus Salami"),
        ("Vegane Salami", "Haus Salami"),
        ("Pizza Salami", "Haus Salami"),
        ("Salami", "Feine Geflügel Salami"),
        ("Salami", "Salami Landjäger"),
        ("Bio Cornichons", "Andere Cornichons"),
        ("Cornichons", "Cornichons mit Honig"),
        ("Cornichons", "Scharfe Cornichons"),
        ("Cornichons", "Salat Cornichons"),
        ("Cornichons", "Gesperrt Cornichons"),
        ("Cornichons", "Cornichons 500 g"),
        ("Oliven", "Andere Oliven"),
    ],
)
def test_no_claim_for_incompatible_or_unspecified_variants(context, name, other):
    unit = "ml" if "Bier" in name or "Bier" in other else "g"
    row = item(name, 500, unit, 6)
    offer = item(other, 500, unit, 2, offer_id=1)
    assert coach_options.candidate(row, [offer], context) is None


@pytest.mark.parametrize(
    "change",
    [
        {"shop": "aldi"},
        {"unit": "Stk"},
        {"unit": "ml"},
        {"quantity": 0},
        {"condition": "App erforderlich"},
        {"max_packs": 1},
        {"source": "receipt"},
        {"id": None},
        {"url": None},
        {"promo": True, "observed": "2026-01-04"},
        {"observed": "2026-01-02"},
        {"valid_from": "2026-01-06"},
        {"valid_to": "2026-01-04"},
        {"delivery_note": "Tiefgekühlt"},
        {"cents": 250},
    ],
)
def test_only_available_and_unconditionally_cheaper_options(context, change):
    row = item("Feine Cornichons")
    offer = dict(item("Kleine Cornichons", 130, "g", 1, offer_id=1), **change)
    assert coach_options.candidate(row, [offer], context) is None


def test_unconfirmed_volume_or_bottle_size_gives_no_beer_comparison(context):
    row = item("Marke A Bier alkoholfrei", 1, "l")
    offer = item("Marke B Bier alkoholfrei", 500, "ml", 1, offer_id=5)
    assert coach_options.candidate(dict(row, quantity=0.33), [offer], context) is None
    assert coach_options.candidate(dict(row, unit="Stk"), [offer], context) is None
    assert coach_options.candidate(row, [dict(offer, quantity=330)], context) is None
    assert coach_options.candidate(row, [dict(offer, quantity=1000)], context) is None


def test_old_snapshot_cannot_undercut_new_quote_or_restriction(context):
    row = item("Premium Cornichons")
    old = item("Andere Cornichons", price=2, offer_id=1, observed="2026-01-04")
    new = dict(old, observed="2026-01-05", id=2, condition="Club")
    for snapshots in ([old, new], [new, old]):
        assert coach_options.candidate(row, snapshots, context) is None
