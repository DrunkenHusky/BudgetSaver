"""Manual variant checks with invented examples, separate from price eligibility."""

from types import SimpleNamespace

import pytest

import coach_options as options
import prices

CONTEXT = SimpleNamespace(blocked=lambda name: "Gesperrt" in name)


@pytest.mark.parametrize(
    "a,b",
    [
        ("TK Kaisergemüse", "ALL SEASONS Gemüsemischung"),
        ("TK Gem. Mix", "Tiefgekühlt Pfannengemüse italienische Art"),
        ("TK Himbeeren", "Marke Himbeeren tiefgefroren"),
        ("TK Erbsen", "Freshona Gartenerbsen tiefgekühlt"),
        ("TK Blattspinat", "ALL SEASONS Blattspinat ungewürzt"),
        ("TK Rahmspinat", "Findus Rahmspinat"),
        ("TK grüne Bohnen", "Gemach Bohnen grün TK"),
        ("Pommes Fr.", "ALL SEASONS Pommes frites"),
        ("Zuckermais Dose", "Mais in der Dose"),
        ("Bio Tomaten geh.", "Naturaplan Bio Gehackte Tomaten"),
        ("XL Bio-Datteltomaten", "Bio Cherrytomaten"),
        ("Kiwi Gold", "Grün Kiwis"),
        ("Frische Hefe", "Marke Hefe"),
        ("Buurebrot", "Bäckerei Bauernbrot"),
        ("Dorf Bagels nature", "Classic Bagel"),
        ("Mayo", "Marke Mayonnaise Classic"),
        ("Marinara Ketchup Zero", "Budget Ketchup zuckerfrei"),
        ("Saft Orange", "Budget Orangensaft"),
        ("Eistee Pfirsich", "Marke Ice Tea Lemon"),
        ("Eistee Zitrone Zero", "Marke Ice Tea Peach Zero"),
        ("Coca-Cola Zero", "Pepsi Zero"),
        ("Sinalco", "Fanta Orange"),
        ("Gazzosa Mandarine", "Gazzosa Zitrone"),
        ("Cott. Ch. Nature", "Milchwerk Hüttenkäse"),
        ("Rahmk. Schei.", "Marke Rahmkäsescheiben"),
        ("Gruyère ger.", "Käserei Gruyère AOP gerieben"),
        ("Hackfl. gemischt", "Bauernhof Gemischtes Hackfleisch"),
        ("Schübli", "Haus Schüblig"),
        ("Wienerli", "Metzger Wiener Würstchen"),
        ("Schinkenhaus Bauern-Saftschinken", "Metzger Kochschinken"),
        ("Räucherlachs", "Nord Lachs geräuchert"),
        ("Klein WC-Papier 3-lagig", "Prix Garantie Toilettenpapier 3-lagig 9 Rollen"),
        ("ToPa", "Gross Toilettenpapier"),
        ("Alufolie 20m", "Aluminiumfolie 20 m"),
        ("Windeln Gr. 3", "Jumbo Windeln Grösse 3"),
        ("Lacura Duschgel", "Cien Cremedusche Frische"),
        ("Marke Shampoo", "Kräuter Familienshampoo"),
        ("Weide Flüssigseife", "Handseife flüssig"),
        ("Pure Zahnpasta", "Original Zahncreme"),
        ("W5 Spülmittel", "Küche Handspülmittel"),
    ],
)
def test_shared_index_and_content_review_independent_of_shop_and_cost(a, b):
    old = {"name": a, "shop": "migros", "cents": 200}
    new = {"name": b, "shop": "coop", "cents": 300, "condition": "App"}
    assert options.group(a) and options.group(a) == options.group(b)
    assert options.review(old, new, CONTEXT)
    assert options.review(new, old, CONTEXT)


@pytest.mark.parametrize(
    "a,b",
    [
        ("Pommes frites", "Süsskartoffel-Pommes Frites"),
        ("TK Rahmspinat", "Frischer Rahmspinat"),
        ("Dosenmais", "Frischer Zuckermais"),
        ("Pommes frites", "Chips Pommes Frites"),
        ("Pommes frites", "Pommes Duchesse"),
        ("Himbeeren", "TK Himbeeren"),
        ("Erdbeeren TK", "TK Beeren Mix"),
        ("TK Blattspinat", "TK Rahmspinat"),
        ("Erbsen TK", "Erbsen in der Dose"),
        ("TK Broccoli", "TK Blumenkohl"),
        ("Frischkäse", "Kräuter Frischkäse"),
        ("Gehackte Tomaten", "Passierte Tomaten"),
        ("Mayonnaise", "Kartoffelsalat Mayonnaise"),
        ("Ketchup", "Marke Ketchup Zero"),
        ("Cola", "Coca Cola Light"),
        ("Cola Zero", "Cola Light"),
        ("Cola", "Sirup Cola"),
        ("Cola", "Marke Cola koffeinfrei"),
        ("Eistee Pfirsich", "Eistee Zitrone Zero"),
        ("Orangensaft", "Bio Orangensaft"),
        ("Orangensaft", "Nektar Orangensaft"),
        ("Saft Orange", "Mandarinensaft"),
        ("Wienerli", "Geflügel Wienerli"),
        ("Salami", "Sandwich Salami"),
        ("Bio Tomaten gehackt", "Gehackte Tomaten"),
        ("Hefe", "Trockenhefe"),
        ("Zahnpasta", "Gesperrt Zahncreme"),
        ("ToPa 3-lagig", "Toilettenpapier 4-lagig"),
        ("ToPa", "Feuchtes WC-Papier"),
        ("Alufolie 12m", "Alufolie 25m"),
        ("Alufolie", "Dünne Alufolie"),
        ("Windeln Gr. 4", "Windeln Grösse 5"),
        ("Windeln", "Baby Windeln"),
        ("Windeln Gr. 4", "Windeln Pants Grösse 4"),
        ("Shampoo", "Shampoo Anti-Schuppen"),
        ("Shampoo", "Haarspülung"),
        ("Duschgel", "Duschgel sensitiv"),
        ("Duschgel", "Duschgel ohne Duftstoffe"),
        ("Zahnpasta", "Kinder Zahncreme"),
        ("Zahnpasta", "Zahncreme Zahnfleischschutz"),
        ("Rasiergel", "Rasierschaum"),
        ("Klein Duschgel", "Duschgel 3 in 1"),
        ("Bar Cola", "Bar Cola 500 ml"),
        ("Andere", "Anderes"),
    ],
)
def test_combinations_do_not_relax_declared_requirements(a, b):
    assert not options.review({"name": a}, {"name": b}, CONTEXT)


@pytest.mark.parametrize(
    "shop,name,expected",
    [
        ("aldi", "KING'S CROWN Gurken", "King’s Crown"),
        ("aldi", "ALDI · MILSANI Joghurt", "Milsani"),
        ("lidl", "Chef Select Hummus", "Chef Select"),
        ("migros", "M-Budget Orangensaft", "M-Budget"),
        ("migros", "MClassic Toast", "M-Classic"),
        ("coop", "Coop Prix Garantie Windeln", "Prix Garantie"),
        ("denner", "Denner Primess Schokolade", "Denner Primess"),
        ("ottos", "Otto's Haushalt", "OTTO’S"),
        ("otto’s", "OTTOS Seife", "OTTO’S"),
        ("coop", "M-Budget Hüttenkäse", None),
        ("denner", "IP-Suisse Brot", None),
        ("denner", "ISANA Shampoo", None),
        ("lidl", "Bio Dinkel", None),
        ("ottos", "Markenübersicht", None),
        ("unknown", "Prix Garantie", None),
    ],
)
def test_shop_specific_display_labels(shop, name, expected):
    assert options.private_label(shop, name) == expected


def entry(name, quantity, unit, price, web=False):
    row = prices.offer(
        {"name": name, "quantity": quantity, "unit": unit, "price": price, "url": "https://example.org/i"},
        "lidl",
        "web" if web else "receipt",
    )
    return dict(row, id=1)


@pytest.mark.parametrize(
    "name,qty,unit,other,size,new_unit,expected",
    [
        ("Tk Erbsen", 1, "kg", "TK Haus-Erbsen", 600, "g", "200 g"),
        ("Cola", 1, "l", "Haus Cola", 60, "cl", "200 ml"),
        ("Windeln Gr. 4", 40, "Stk", "Andere Windeln Gr. 4", 22, "Stk", "4 Stk."),
    ],
)
def test_manual_surplus_has_the_correct_unit(name, qty, unit, other, size, new_unit, expected):
    row = entry(name, qty, unit, 8)
    option = options.candidate(row, [entry(other, size, new_unit, 3, True)], CONTEXT)
    assert option["packs"] == 2 and option["saving"] == 200 and expected in option["caution"]


def test_no_unknown_counts_or_conversion_between_weight_and_count():
    row = entry("Kiwi Gold", 1, "Stk", 6)
    assert options.candidate(row, [entry("Kiwi grün", 1, "kg", 2, True)], CONTEXT) is None
    assert options.amount(entry("ToPa", 1, "Stk", 4), options.group("ToPa")) == 0
