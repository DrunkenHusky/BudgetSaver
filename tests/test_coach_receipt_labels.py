"""Synthetic short labels and purchasable alternatives, independent of real receipts."""

from types import SimpleNamespace

import pytest

import coach_products as coach
import prices


@pytest.mark.parametrize(
    "group, labels",
    [
        ("produce", ["TK Himbeeren", "TK Rahmspinat", "Hackspinat", "Baby-Spinat", "TK Kräuter"]),
        ("produce", ["Gemüsemischung mit Bohnen", "Gem. Mix", "Kaisergemüse", "Zuckermais", "Zucker Mais"]),
        ("produce", ["Datteln entsteint", "Mango", "Kiwi Gold", "Heidelbeeren tiefgekühlt"]),
        ("produce", ["Mini Datteltomaten", "Bio Kaki", "Herbstgemüse tiefgekühlt"]),
        ("staples", ["Teig", "Blätterteig Butter", "Kuchenteig", "Eier Tagliatelle", "3-Eier Teigwaren"]),
        (
            "staples",
            ["Konserven", "Dosenmais", "Zuckermais Dose", "Gehackte Tomaten", "Tomaten in der Dose"],
        ),
        ("staples", ["Backzutaten", "Backpulver", "Trockenhefe", "Vanillinzucker", "Maisstärke"]),
        ("staples", ["Tomaten geh. nature", "Pommes Fr. Ofen", "Sesam Bagel", "Mayo light"]),
        ("staples", ["Pommes", "Weissmeh]", "Dinkelbrétchen"]),
        ("dairy", ["Eier", "Eier Boden 10er", "Magerquark", "Frischkäse", "Frischkaese", "Mini Babybel"]),
        ("dairy", ["Dosenrahm", "Danonino weniger Zucker", "Cottage Cheese", "Rahmk. mild"]),
        ("household", ["Babyartikel", "Baby-Pflegetücher", "Windeln", "Babymilch", "Baby Brei Apfel"]),
        (
            "household",
            ["Alufolie", "Backpapier", "Küchenrolle", "Waschgel", "Rasierschaum", "ToPa Recycling"],
        ),
        ("treats", ["Schokoladeneier", "Kinder Überraschungs-Eier", "Bananenchips"]),
        ("drinks", ["Kräutertee", "Cola Dose", "Gazzosa Limone", "Sinalco Zero", "Ice Tea Mango"]),
        ("meat", ["Rinds-Hack", "Schweinsgehacktes", "Kalbswienerli", "Saftschinken", "Hackfl. Rind"]),
        ("meat", ["Bergluftstangen scharf", "Raucherlachs", "Schubli gross"]),
        ("drinks", ["Alkoholfrei", "Radler alkoholfrei"]),
        ("other", ["Unbekannter Artikel", "Katzenfutter Lachs"]),
    ],
)
def test_category_does_not_depend_on_a_matching_alternative(group, labels):
    assert len(coach.CATEGORIES) == 8
    assert {s: coach.category(s) for s in labels} == dict.fromkeys(labels, group)


@pytest.mark.parametrize(
    "a,b",
    [
        ("Eier Boden 10er", "Eier Freiland"),
        ("Eier Boden 10er", "Eier 10 Stück"),
        ("Eier Bod.", "Frischeier"),
        ("Eier Bodenh.", "Freilandeier"),
        ("Eier", "Eier Tagliatelle"),
        ("Zucker", "Zucker Mais"),
        ("Butter", "Blätterteig Butter"),
        ("Äpfel", "Baby Brei Äpfel"),
        ("Tomaten", "Tomaten Dose"),
        ("Tomaten", "Tomaten geh."),
        ("Lachsfilet", "Lachs marin."),
        ("Lachsfilet", "Raeucher-Lachs"),
        ("Pouletbrust", "Pouletbrust maniniert"),
        ("Gruyère", "Gruyère mild ger."),
        ("Halbrahm", "Halbrahm sauer"),
        ("Peperoni grün", "Peperoni rot"),
        ("Äpfel Gala", "Äpfel Granny Smith"),
        ("Tomaten", "Passierte Tomaten"),
        ("Passata", "Bio Passierte Tomaten"),
        ("Passierte Tomaten", "Passata Basilikum"),
        ("Broccoli", "TK-Broccoli"),
        ("Broccoli", "Gemüsemix Broccoli"),
        ("Heidelbeeren frisch", "Tiefkühl Heidelbeeren"),
        ("Erdbeeren", "Erdbeeren frozen"),
    ],
)
def test_no_savings_based_on_an_ingredient_or_different_preparation(a, b):
    assert not coach.comparable(a, b)
    assert not coach.comparable(b, a)


def row(title, quantity, unit, price, offer_id=None, **extra):
    offer = prices.offer(
        {
            "name": title,
            "quantity": quantity,
            "unit": unit,
            "price": price,
            "url": "https://example.org/item",
        },
        "aldi",
        "web" if offer_id else "receipt",
    )
    return dict(offer, id=offer_id, **extra)


CONTEXT = SimpleNamespace(blocked=lambda _: False)


def test_egg_husbandry_must_be_known_and_match_a_declared_requirement():
    receipt = row("Eier Boden 10er", 10, "Stk", 6)
    wrong = [row("Freilandeier", 10, "Stk", 3, 1), row("Eier", 10, "Stk", 2, 2)]
    assert coach.candidate(receipt, wrong, CONTEXT) is None
    equivalent = row("Eier aus Bodenhaltung", 10, "Stk", 5, 3)
    result = coach.candidate(receipt, [*wrong, equivalent], CONTEXT)
    assert (result["id"], result["saving"]) == (3, 100)


def test_frozen_delivery_note_is_also_a_veto():
    receipt = row("Heidelbeeren", 250, "g", 4)
    alternative = row("Andere Heidelbeeren", 250, "g", 2, 1, delivery_note="Tiefkühlware")
    assert coach.candidate(receipt, [alternative], CONTEXT) is None


def test_plain_passata_compares_only_with_strained_tomatoes_in_whole_packs():
    receipt = row("Passata", 750, "g", 3)
    alternatives = [
        row("Tomaten gehackt", 750, "g", 1, 1),
        row("Passierte Tomaten", 500, "g", 1, 2),
        row("Bio Passierte Tomaten", 750, "g", 1.50, 3),
    ]
    result = coach.candidate(receipt, alternatives, CONTEXT)
    assert (result["id"], result["packs"], result["saving"]) == (2, 2, 100)
