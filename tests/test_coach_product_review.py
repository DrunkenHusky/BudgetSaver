"""Shop titles can describe ingredients, seeds and variants, not just basic foods."""

from types import SimpleNamespace

import pytest

import coach_products as coach
import prices


@pytest.mark.parametrize(
    ("item", "wrong"),
    [
        ("Living Seeds · Salatgurke · Bio, Pepino La Diva", "Gurken Bio"),
        ("Auflauf von Zucchini", "Zucchetti"),
        ("NATURE'S GOLD Kartoffeltaschen, Spinat-Mozzarella", "Mozzarella"),
        ("ALMARE SEAFOOD Sardellenfilets, Knoblauch-Peter", "LE GUSTO Knoblauch"),
        ("GOOD CHOICE Baguette, Knoblauch", "Knoblauch"),
        ("Rio Mare Thunfisch in Olivenöl", "Olivenöl"),
        ("Gala 3-Eier Hörnli mittel 500g", "Eier"),
        ("Bratwurst · Broccoli & Käse", "Broccoli"),
        ("Betty Bossi Spaghetti Cinque P", "Spaghetti"),
        ("BACK FAMILY Kuvertüre, Vollmilch", "Vollmilch"),
        ("Rapsöl HOLL", "Rapsöl"),
        ("Haferflocken fein", "Haferflocken grob"),
        ("Kartoffeln festkochend", "Kartoffeln mehligkochend"),
        ("Mozzarelline", "Mozzarella"),
        ("Pouletbrust Medaillons", "Pouletbrust"),
        ("Dinkelspaghetti", "Spaghetti"),
        ("Zenbu Sushi Reis", "Langkornreis"),
        ("Reis Thai Jasmine", "Risottoreis"),
        ("Jogurt Nature 3,5% Fett", "Joghurt Nature 1.5%"),
        ("Gruyère 12 Monate", "Gruyère 6 Monate"),
        ("Vollmilch hochpasteurisiert", "Vollmilch pasteurisiert"),
        ("Linsen rot", "Linsen grün"),
        ("Mineralwasser still", "Mineralwasser mit Kohlensäure"),
    ],
)
def test_not_an_interchangeable_product(item, wrong):
    assert not coach.comparable(item, wrong)
    assert not coach.comparable(wrong, item)


@pytest.mark.parametrize(
    ("item", "replacement"),
    [
        ("Zenbu Sushi Reis", "Saitaku Sushi Reis"),
        ("Blue Elephant Reis Thai Jasmine", "Thai Kitchen Jasminreis"),
        ("Gallo Carnaroli Reis Risotto", "Prix Garantie Risottoreis"),
        ("Jogurt Nature 3,5% Fett", "Joghurt Nature 3.5%"),
        ("Naturafarm Eier aus Freilandhaltung 70g+ 6 Stück", "Freilandeier 70+"),
        ("Spaghetti Integrale", "Vollkornspaghetti"),
        ("Pasta Spaghetti", "Spaghetti"),
        ("Kokosmilch", "Kokosnussmilch"),
        ("Mineralwasser ohne Kohlensäure", "Mineralwasser Naturelle"),
    ],
)
def test_same_type_with_different_wording(item, replacement):
    assert coach.comparable(item, replacement)


def offer(name, price, row_id, quantity=6, unit="Stk"):
    row = prices.offer(
        {
            "name": name,
            "price": price,
            "quantity": quantity,
            "unit": unit,
            "url": f"https://example.org/{row_id}",
        },
        "coop",
        "web" if row_id else "receipt",
    )
    return dict(row, id=row_id)


def test_egg_size_limits_saving_even_when_both_offers_are_six_packs():
    purchased = offer("Naturafarm Eier aus Freilandhaltung 70g+ 6 Stück", 4.95, 0)
    products = [
        offer("Freilandeier 53g+ 6 Stück", 3.30, 1),
        offer("Freilandeier 6 Stück", 3.70, 2),
        offer("Freilandeier 70g+ 6 Stück", 4.75, 3),
    ]
    alt = coach.candidate(purchased, products, SimpleNamespace(blocked=lambda _: False))
    assert (alt["id"], alt["saving"]) == (3, 20)


def test_size_suffix_does_not_make_an_alternative():
    purchased = offer("Naturaplan Bio Blumenkohl", 4, 0, 500, "g")
    same = offer("Naturaplan Bio Blumenkohl ca. 500g", 3, 1, 500, "g")
    assert coach.candidate(purchased, [same], SimpleNamespace(blocked=lambda _: False)) is None
