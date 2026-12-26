"""Budget hints should compare the actual receipt line with a purchasable replacement."""

from datetime import date, timedelta

import pytest

import coach_products as coach
import config
import household
import prices
import storage

DAY = date(2026, 5, 18)


@pytest.fixture
def context(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(prices, "today", lambda: DAY)
    monkeypatch.setattr(storage, "today", lambda: DAY)
    storage.init()
    return household.Context(household.Profile(avoid=["Blockiert"]))


def product(name, amount=1, unit="l", price=2, *, shop="coop", source="web", row_id=1, **extra):
    row = prices.offer(
        {
            "name": name,
            "quantity": amount,
            "unit": unit,
            "price": price,
            "url": f"https://example.org/{row_id}",
            **extra,
        },
        shop,
        source,
    )
    return dict(row, id=row_id)


@pytest.mark.parametrize(
    ("name", "label", "group"),
    [
        ("Valflora · Vollmilch · PAST", "Vollmilch", "dairy"),
        ("Prix Garantie Vollmilch UHT 3.5%", "Vollmilch", "dairy"),
        ("Schweizer Freilandeier", "Eier", "dairy"),
        ("Kochbutter", "Butter", "dairy"),
        ("M-Budget Joghurt Nature", "Joghurt Nature", "dairy"),
        ("Karotten IP Suisse", "Rüebli", "produce"),
        ("Banane Bio", "Bananen", "produce"),
        ("Kartoffeln Raclette", "Kartoffeln", "produce"),
        ("Rispentomaten", "Tomaten", "produce"),
        ("Hähnchenbrust", "Pouletbrust", "meat"),
        ("Lachsfilets", "Lachs", "meat"),
        ("Barilla Spaghetti", "Spaghetti", "staples"),
        ("Ruchbrot", "Brot", "staples"),
        ("Alnatura Haferflocken", "Haferflocken", "staples"),
        ("WC-Papier", "Toilettenpapier", "household"),
        ("Tabs für Geschirrspülmaschine · Geschirrspültabs", "Geschirrspültabs", "household"),
        ("Jubilor Kaffee Classique gemahlen", "Kaffee gemahlen", "drinks"),
        ("Gemahlener Kaffee", "Kaffee gemahlen", "drinks"),
        ("Mineralwasser still", "Mineralwasser", "drinks"),
        ("Cola Zero", None, "drinks"),
        ("Milchschokolade", None, "treats"),
        ("Vollmilch Schokolade", None, "treats"),
        ("Chips Paprika", None, "treats"),
        ("Windeln Grösse 3", None, "household"),
        ("Waschmittel flüssig", None, "household"),
        ("Katzenfutter Lachs", None, "other"),
        ("Artikel 123", None, "other"),
    ],
)
def test_family_and_category(name, label, group):
    assert coach.category(name) == group and group in coach.CATEGORIES
    assert coach.family(name) == label


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("Bio Eier", "Bodenhaltungseier"),
        ("Freilandeier", "Eier Bodenhaltung"),
        ("Vollmilch laktosefrei", "Vollmilch"),
        ("Milch", "Vollmilch"),
        ("Vollmilch UHT", "Vollmilch pasteurisiert"),
        ("Lachs", "Katzenfutter Lachs"),
        ("Lachsfilet", "Lachs geräuchert"),
        ("Joghurt Nature", "Joghurt Erdbeere"),
        ("Gurken", "Essiggurken"),
        ("Rüebli", "Rüebli Marzipan"),
        ("Tomaten", "Tomaten geschält"),
        ("Spaghetti", "Spaghetti Bolognese"),
        ("Spaghetti", "Vollkornspaghetti"),
        ("Penne glutenfrei", "Penne"),
        ("Brot", "Vollkornbrot"),
        ("Eier", "Eier Spaghetti"),
        ("Kaffee gemahlen", "Bohnenkaffee"),
        ("Kaffee gemahlen", "Kaffee gemahlen entkoffeiniert"),
        ("Pouletbrust", "Nuggets Pouletbrust"),
        ("Butter", "Erdnussbutter"),
        ("Zitrone", "Geschirrspülpulver Zitrone"),
        ("Milch", "Ofenfleischkäse Vollmilch"),
        ("Unbekannt", "unbekannt"),
    ],
)
def test_preserve_restrictions_and_reject_mixed_or_unrelated_items(a, b):
    assert not coach.comparable(a, b)
    assert not coach.comparable(b, a)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("Valflora Vollmilch", "Prix Garantie Vollmilch"),
        ("Vollmilch laktosefrei", "Vollmilch ohne Laktose"),
        ("M-Budget Karotten", "Schweizer Rüebli"),
        ("Kaffee gemahlen", "Gemahlener Kaffee Classico"),
        ("IP-Suisse Eier Freilandhaltung", "Schweizer Freilandeier"),
    ],
)
def test_equivalent_product_types_across_brands(a, b):
    assert coach.comparable(a, b) and coach.comparable(b, a)


def test_storage_receipt_line_total_and_actual_offer_id(context):
    paid = prices.offer(
        {"name": "Valflora Vollmilch", "quantity": 2.5, "unit": "l", "price": 6}, "coop", "receipt"
    )
    storage.register("coop", "receipt", DAY.isoformat(), [paid])
    storage.store_web(
        "coop",
        [
            {
                "name": "Prix Garantie Vollmilch",
                "quantity": 1,
                "unit": "l",
                "price": 1.30,
                "url": "https://example.org/1",
            },
            {
                "name": "Grosspack Vollmilch",
                "quantity": 2,
                "unit": "l",
                "price": 1.99,
                "url": "https://example.org/2",
            },
            {
                "name": "Vollmilch PET",
                "quantity": 125,
                "unit": "cl",
                "price": 2,
                "url": "https://example.org/3",
            },
        ],
    )
    rows = storage.records()
    receipt = next(r for r in rows if r["source"] == "receipt")
    target = next(r for r in rows if r["name"] == "Prix Garantie Vollmilch")
    quote = coach.candidate(receipt, rows, context)
    assert quote == dict(prices.price_for(receipt, target), saving=210)
    assert (quote["id"], quote["packs"], quote["total"], quote["per"], quote["base"]) == (
        target["id"],
        3,
        390,
        130,
        "l",
    )
    assert receipt["cents"] == 600 and "saving" not in target


def test_same_shop_current_eligible_unconditional_offer_only(context):
    receipt = product("Marke Vollmilch", price=4, source="receipt")
    offers = [
        product("Andere Vollmilch", shop="migros"),
        product("Marke · Vollmilch"),
        product("Blockiert Vollmilch"),
        product("Bio Vollmilch"),
        product("Vollmilch nur ab 3", condition="Mindestens 3"),
        product("Bon Vollmilch", source="receipt"),
        product("Vollmilch nicht günstiger", price=4),
        product("Flugblatt Vollmilch", source="flyer", valid_to=(DAY - timedelta(days=1)).isoformat()),
        product("Künftig Vollmilch", valid_from=(DAY + timedelta(days=1)).isoformat()),
        product("Vergangen Vollmilch", observed=(DAY - timedelta(days=3)).isoformat()),
        product("Vollmilch", row_id=None),
    ]
    assert coach.candidate(receipt, offers, context) is None
    flyer = product("Budget Vollmilch", price=3, source="flyer", row_id=51, valid_to=DAY.isoformat())
    assert coach.candidate(receipt, offers + [flyer], context) == dict(
        prices.price_for(receipt, flyer), saving=100
    )


def test_compare_total_outlay_with_strict_surplus_limit(context):
    receipt = product("Spaghetti No 5", 1, "kg", 6, source="receipt")
    cheap_bulk = product("Spaghetti Grosspack", 1501, "g", 2)
    small = product("Spaghetti Classic", 300, "g", 1)
    assert coach.candidate(receipt, [cheap_bulk], context) is None
    assert coach.candidate(receipt, [small], context)["saving"] == 200
    exact_limit = product("Spaghetti Grosspack", 750, "g", 1.75)
    best = coach.candidate(receipt, [cheap_bulk, small, exact_limit], context)
    assert best["name"] == exact_limit["name"] and best["saving"] == 250
    assert coach.candidate(receipt, [dict(exact_limit, max_packs=1)], context) is None


@pytest.mark.parametrize(
    ("name", "qty", "unit", "new_qty", "new_unit"),
    [
        ("Waschmittel", 1, "Stk", 1, "Stk"),
        ("Eier", 6, "Stk", 1, "Stk"),
        ("Eier", 6, "Stk", 360, "g"),
        ("Äpfel", 1, "Stk", 1, "kg"),
        ("Brot", 1, "Stk", 1, "Stk"),
        ("Toilettenpapier", 1, "Stk", 1, "Stk"),
        ("Milch", 1, "l", 1, "kg"),
        ("Butter", 1, "Stk", 250, "g"),
        ("Kaffee gemahlen", 1, "Stk", 1, "Stk"),
    ],
)
def test_no_guessing_ambiguous_counts_or_mixing_units(context, name, qty, unit, new_qty, new_unit):
    receipt = product("Marke " + name, qty, unit, 10, source="receipt")
    alternative = product("Budget " + name, new_qty, new_unit, 0.2)
    assert coach.candidate(receipt, [alternative], context) is None


def test_real_counts_without_weight_conversion(context):
    receipt = product("Eier Schweizer Freilandhaltung", 10, "Stk", 6, source="receipt")
    alternative = product("Freilandeier", 6, "Stk", 2.50)
    quote = coach.candidate(receipt, [alternative], context)
    assert quote["packs"] == 2 and quote["saving"] == 100


def test_superseded_web_snapshot_no_longer_counts_even_if_recent(context):
    receipt = product("Valflora Vollmilch", price=3, source="receipt")
    latest = product("Prix Garantie Vollmilch", price=3.20)
    older = dict(latest, id=7, observed=(DAY - timedelta(days=1)).isoformat(), cents=140)
    for options in ([older, latest], [latest, older]):
        assert coach.candidate(receipt, options, context) is None


def test_different_layer_counts_and_unclear_quantities_are_not_equivalent(context):
    receipt = product("Marke Toilettenpapier 3-lagig", 12, "Stk", 9, source="receipt")
    alternatives = [
        product("Toilettenpapier 2-lagig", 12, "Stk", 4),
        product("Toilettenpapier 3-lagig", 1, "Stk", 0.20),
    ]
    assert not coach.candidate(receipt, alternatives, context)
    alternatives.append(product("Recycling Toilettenpapier 3-lagig 6 Rollen", 6, "Stk", 3))
    assert coach.candidate(receipt, alternatives, context)["saving"] == 300
