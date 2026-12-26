"""Offline checks against the Swiss association calendars reviewed on 26 December 2026."""

import pytest

from swiss_season import check


@pytest.mark.parametrize(
    "name,label,months",
    [
        ("Coop Naturaplan Bio Rispentomaten 500g", "Tomaten", range(4, 12)),
        ("Cherry-Tomaten", "Tomaten", range(4, 12)),
        ("Salatgurke Spanien", "Gurken", range(4, 10)),
        ("Erdbeeren à 250 g", "Erdbeeren", range(4, 11)),
        ("M-Budget Äpfel Gala", "Äpfel", range(7, 11)),
        ("IP-Suisse Karotten", "Rüebli", range(6, 11)),
        ("Schweizer Ruebli", "Rüebli", range(6, 11)),
        ("RÜBLI", "Rüebli", range(6, 11)),
        ("Brokkoli", "Broccoli", range(5, 12)),
        ("Zucchini", "Zucchetti", range(5, 11)),
        ("Kartoffeln festkochend 2.5 kg", "Kartoffeln", range(6, 11)),
        ("Bio Federkohl", "Federkohl", (1, 2, 3, 10, 11, 12)),
        ("Grüne Bohnen", "Bohnen", range(6, 11)),
    ],
)
def test_recognises_fresh_produce_and_inclusive_months(name, label, months):
    for month in months:
        result = check(name, month, "Lieferung Di.–Sa.")
        assert result["label"] == label
        assert result["months"] == list(months)
        assert result["status"] == "in"
        assert result["alternatives"] == []


@pytest.mark.parametrize(
    "name,month,status",
    [
        ("Apfel", 12, "stored"),
        ("Aepfel", 6, "stored"),
        ("Birnen", 5, "stored"),
        ("Birnen", 6, "out"),
        ("Birnen", 8, "in"),
        ("Möhren", 5, "stored"),
        ("Rüebli", 6, "in"),
        ("Rüebli", 11, "stored"),
        ("Randen", 1, "stored"),
        ("Knollensellerie", 3, "stored"),
        ("Zwiebeln", 4, "stored"),
        ("Kartoffeln", 2, "stored"),
        ("Kürbis", 2, "stored"),
        ("Kürbis", 3, "out"),
        ("Kürbis", 10, "in"),
        ("Rosenkohl", 12, "stored"),
        ("Rosenkohl", 2, "out"),
        ("Lauch", 1, "in"),
    ],
)
def test_separates_swiss_harvest_from_storage(name, month, status):
    assert check(name, month)["status"] == status


@pytest.mark.parametrize("month", [0, 13, True, None, "12", 10.5])
def test_invalid_month_has_no_prediction(month):
    assert check("Apfel", month) is None


@pytest.mark.parametrize(
    "name",
    [
        "",
        "Banane",
        "Orangen",
        "Milch",
        "Apfelmus",
        "Apfelsaft",
        "Apfel Saft",
        "Apfel-Birne",
        "Tomaten und Gurken",
        "Tomaten gehackt",
        "Cherrytomaten in der Dose",
        "Passierte Tomaten",
        "Tomaten-Püree",
        "Tomatensauce",
        "Dosen Tomaten",
        "Dörr-Tomaten",
        "Pelati Tomaten",
        "Erdbeeren Joghurt",
        "Bio TK Erdbeeren",
        "Erdbeeren tiefgekühlt",
        "Erdbeerglace",
        "Karotten Konserven",
        "Rüebli Kuchen",
        "Rüeblitorte",
        "Ravioli Tomaten Mozzarella",
        "Gurken Salat",
        "Essiggurken",
        "Paprika gemahlen",
        "Broccoli Suppe",
        "Gschwellti",
        "Weisse Bohnen",
        "Kaffee Bohnen",
        "Eingelegte Gurken",
        "Apfel Orange Smoothie",
        "Kürbis-Mischung",
        "Gemüsebeutel 500g",
        "Broccoli-Samen",
        "Kirschen im Glas",
    ],
)
def test_ignores_processed_frozen_mixed_and_unrecognised_titles(name):
    assert check(name, 1) is None


@pytest.mark.parametrize(
    "note",
    [
        "TK",
        "Tiefgekühlt · Nur Di.–Sa.",
        "Tiefkühlprodukte",
        "tiefgekuehlt",
        "gefroren",
        "Lagern bei −18 °C",
        "Surgelés",
        "In der Dose",
        "Konserven",
        "Saft",
        "Frisch gekocht",
    ],
)
def test_note_can_disqualify_an_otherwise_fresh_title(note):
    assert check("Broccoli", 2, note) is None


def test_same_kind_suggestions_are_in_harvest_or_explicitly_stored():
    labels = (
        "Tomaten Gurken Broccoli Zucchetti Rüebli Randen Knollensellerie Auberginen Peperoni Blumenkohl "
        "Kohlrabi Erbsen Bohnen Eisbergsalat Rucola Nüsslisalat Fenchel Spinat Radieschen Lauch Federkohl "
        "Spargeln Zwiebeln Kartoffeln Kürbis Rosenkohl Erdbeeren Himbeeren Heidelbeeren Brombeeren "
        "Johannisbeeren Kirschen Zwetschgen Äpfel Birnen Aprikosen"
    ).split()
    for label in labels:
        for month in range(1, 13):
            row = check(label, month)
            assert set(row) == {"label", "kind", "months", "status", "url", "alternatives"}
            assert row["label"] == label
            assert row["url"].startswith(
                "https://www.swissfruit.ch/de/fruit/"
                if row["kind"] == "fruit"
                else "https://www.gemuese.ch/gemuesearten/"
            )
            assert (row["status"] == "in") == (month in row["months"])
            suggestions = row["alternatives"]
            if row["status"] != "out":
                assert suggestions == []
                continue
            assert 1 <= len(suggestions) <= 3
            assert len(suggestions) == len(set(suggestions))
            for title in suggestions:
                alternate = check(title, month)
                assert alternate["kind"] == row["kind"]
                assert alternate["label"] != label
                assert alternate["status"] == ("stored" if title.endswith(" (Lagerware)") else "in")


def test_results_never_mutate_shared_data():
    first = check("Erdbeeren", 1)
    first["months"].clear()
    first["alternatives"].clear()
    next_result = check("Erdbeeren", 1)
    assert next_result["months"] == list(range(4, 11))
    assert next_result["alternatives"] == ["Äpfel (Lagerware)", "Birnen (Lagerware)"]
