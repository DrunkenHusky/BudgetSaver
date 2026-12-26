"""Regression cases from Swiss public listing titles. No live catalogue or API needed."""

import pytest

import config
import matching
import prices
import storage


@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA", tmp_path)
    storage.init()


def product(name, price, amount=500, unit="g"):
    return prices.offer(
        {
            "name": name,
            "price": price,
            "quantity": amount,
            "unit": unit,
            "url": "https://example.org/product",
        },
        "migros",
    )


@pytest.mark.parametrize(
    "query,wrong",
    [
        ("Zucker", "LC1 · Probiotisches Joghurt · Nature ohne Zucker"),
        ("Salz", "LE GUSTO Ketchup, 40% weniger Zucker und Salz"),
        ("Salz", "SNACK FUN Smiling Bear, Salz"),
        ("Käse", "SNACK FUN Twisted Sticks, Käse"),
        ("Käse", "Bio Regio Gruyère Vollmilch past PET"),
        ("Schinken", "Sandwich XXL, Schinken-Käse"),
        ("Huhn", "Asia Instant Nudeln, Huhn"),
        ("Fleisch", "Bouillon Stangen Trio, Fleisch"),
        ("Schokolade", "Premium-Müesli, Schokolade"),
        ("Erdbeeren", "Proteinjoghurt Erdbeere"),
        ("Bananen", "Energy Milk Protein Erdbeere -Banane"),
        ("Zitronen", "Brausetabletten Zitrone"),
        ("Peperoni", "Denner Paprika"),
        ("Peperoni", "Antipasti grüne Peperoni"),
        ("Salat", "Salat-Ei Pic-Nic Schweiz"),
        ("Spargel", "Spargel Broccoli Bimi"),
        ("Orangen", "Äpfel Cox Orange"),
        ("Bohnen", "Boncampo Bohnenkaffee"),
        ("Kaffeebohnen", "Naturaplan Bio Lungo Kaffeebohnen gemahlen"),
        ("Geschirrspültabs", "Javel Tabs"),
        ("Geschirrspültabs", "Maschinenpfleger Tabs"),
    ],
)
def test_ingredient_or_flavour_cannot_fill_a_list_entry(query, wrong):
    assert not prices.matches(query, wrong)
    assert prices.matches(wrong, wrong)


@pytest.mark.parametrize(
    "query,title",
    [
        ("Joghurt Natur", "Prix Garantie Jogurt Nature"),
        ("Naturjoghurt", "M-Budget · Joghurt · Nature"),
        ("Joghurt Nature", "Naturaplan Bio Jogurt Natur"),
        ("Kaffee gemahlen", "BARISSIMO Gemahlener Kaffee, Classico Intenso"),
        ("Gemahlener Kaffee", "Naturaplan Bio Lungo Kaffeebohnen gemahlen"),
        ("Kaffeebohnen", "Boncampo Bohnenkaffee"),
        ("Kaffee Bohnen", "Boncampo Bohnenkaffee"),
        ("Bohnenkaffee", "Bio Kaffeebohnen"),
        ("Peperoni", "Paprika rot"),
        ("Zucker", "Naturaplan Bio Kristallzucker"),
        ("Joghurt ohne Zucker", "LC1 Probiotisches Joghurt Nature ohne Zucker"),
    ],
)
def test_index_comparison_and_history_agree_on_titles(home, query, title):
    article = {"name": query, "quantity": 1, "unit": "kg"}
    offers = [product(title, 3.49)]
    matcher = matching.Matcher([query])
    plan = prices.plan([article], offers, matcher=matcher)
    [choice] = prices.comparison(article, offers, matcher=matcher)
    assert plan["rows"][0]["best"] == choice
    assert choice["total"] == prices.history(article, offers)["best"]["total"] == 698


def test_dishwasher_tablets_require_a_known_count(home):
    article = {"name": "Geschirrspültabs", "quantity": 30, "unit": "Stk"}
    offers = [
        product("M-Budget · All in One Tabs", 4.15, 50, "Stk"),
        product("Geschirrspül-Tabs", 0.10, 1, "Stk"),
        product("Spülmaschinentabs", 0.10, 300, "g"),
        product("Javel Tabs", 1, 35, "Stk"),
        product("Handymatic Classic Tabs", 3.90, 20, "Stk"),
        product("Geschirrspültabs", 11.90, 32, "Stk"),
    ]
    result = prices.comparison(article, offers, matcher=matching.Matcher([article["name"]]))
    assert [(o["packs"], o["total"]) for o in result] == [(1, 415), (2, 780), (1, 1190)]


@pytest.mark.parametrize(
    "query,title",
    [
        ("Kaffeebohnen", "Gemahlener Kaffee"),
        ("Kaffee gemahlen", "Bohnenkaffee"),
        ("Erdbeeren", "Proteinjoghurt Erdbeere"),
        ("Zucker", "Joghurt ohne Zucker"),
    ],
)
def test_semantic_evidence_does_not_override_variant_or_ingredient_guards(home, query, title):
    matcher = matching.Matcher([query])
    matcher.rules[query] = {"term": title, "products": {title: "same"}}
    assert matcher.check(query, product(title, 1)) is None
