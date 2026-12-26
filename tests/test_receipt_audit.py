"""Synthetic receipt regressions. No external models, photos or customer records."""

import pytest

import documents


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "")


def receipt(body, shop="ALDI SUISSE"):
    return documents.extract(f"{shop}\n07.04.2025\n{body}".encode(), "synthetic.txt", "receipt")


def rows(result):
    return [
        (item["name"], item["quantity"], item["unit"], item["price"], item["promo"])
        for item in result["items"]
    ]


def warns(result, word):
    return any(word.casefold() in line.casefold() for line in result["warnings"])


def test_discounts_unit_counts_and_net_weight_are_audited_independently():
    result = receipt("""
        000001 Mais 240 g 2.40 A
        Rabatt 25.0% -0.60 A
        000001 Mais 240 g 2.40 A
        4 x 0.80
        000002 Traubensaft 250 ml 3.20 A
        000003 Sellerie 2.80 A
        (B) 0.704 kg - (PT) 0.004 kg
        (N) 0.700 kg x 4.00 CHF/kg
        ***Cardholder Receipt***
        ALDI PREIS 10-20
        TWINT CHF 10.20
        7 Artikel
        Nächste Woche im Angebot
        000004 Plätzli 3.20 A
    """)
    assert result["shop"] == "aldi"
    assert result["observed"] == "2025-04-07"
    assert rows(result) == [
        ("Mais", 240, "g", 1.80, True),
        ("Mais", 240, "g", 2.40, False),
        ("Traubensaft", 1000, "ml", 3.20, False),
        ("Sellerie", 0.7, "kg", 2.80, False),
    ]
    assert result["receipt_total"] == result["items_total"] == 1020
    audit = result["receipt_check"]
    assert audit["counted"] == audit["printed_count"] == 7
    assert audit["discount_count"] == 1 and audit["discount_cents"] == 60
    assert result["catalogue_refs"] == [("000001", 1), ("000001", 1), ("000002", 4), ("000003", 1)]
    assert not result["warnings"]


def test_repeated_purchases_keep_their_own_discount_including_printed_rounding():
    result = receipt("""
        000120 Reiswaffeln 2.75 A
        Rabatt 50,0% −1,38 A
        000120 Reiswaffeln 2.75 A
        Rabatt 20% -0.55 A
        000120 Reiswaffeln 2.75 A
        Total CHF 6.32
        3 Artikel
    """)
    assert [item["price"] for item in result["items"]] == [1.37, 2.20, 2.75]
    assert [item["promo"] for item in result["items"]] == [True, True, False]
    assert result["receipt_check"]["discount_count"] == 2
    assert result["receipt_check"]["discount_cents"] == 193
    assert result["receipt_total"] == result["items_total"] == 632
    assert not result["warnings"]


@pytest.mark.parametrize(
    "line",
    [
        "Rabatt 40% -0.30",
        "Rabatt 50% -4.00",
        "Rabatt 100% -4.00",
        "Zwischensumme 4.00\nRabatt 25% -1.00",
        "Zwischentotal 4.00\nRabatt 25% -1.00",
    ],
)
def test_uncertain_discount_never_changes_the_last_product(line):
    result = receipt(f"Fenchel 4.00\n{line}\nTotal 3.00")
    assert rows(result) == [("Fenchel", 1, "Stk", 4.00, False)]
    assert result["receipt_check"]["discount_count"] == 0
    assert result["receipt_check"]["discount_cents"] == 0
    assert result["receipt_total"] == 300 and result["items_total"] == 400
    assert warns(result, "Rabatt") and warns(result, "Bontotal")


def test_discount_after_another_discount_is_not_applied_again():
    result = receipt("Tofu 4.00\nRabatt 50% -2.00\nRabatt 50% -1.00\nTotal 2.00")
    assert rows(result) == [("Tofu", 1, "Stk", 2.00, True)]
    assert result["receipt_check"]["discount_count"] == 1
    assert warns(result, "Rabatt")


@pytest.mark.parametrize("payment", ["TWINT CHF 6.40", "TWINT 6,40", "TOTAL-EFT CHF 6.40"])
def test_aldi_dash_total_needs_independent_corroboration(payment):
    result = receipt(f"Kakao 6.40\nALDI-PREIS CHF 6–40\n{payment}\nAktion Senf 1.10")
    assert result["receipt_total"] == result["items_total"] == 640
    assert len(result["items"]) == 1


@pytest.mark.parametrize("other", ["", "TWINT CHF 6.45", "Kakao 6.40", "TWINT CHF 16.40"])
def test_unverified_dash_is_never_repaired_from_the_items_or_another_amount(other):
    result = receipt(f"Kakao 6.40\nALDI PREIS 6-40\n{other}")
    assert result["receipt_total"] is None
    assert result["items_total"] == 640


def test_wrong_unit_price_does_not_multiply_size_or_fabricate_a_match():
    result = receipt("3 × 1.20\n000910 Flocken 200 g 3.50\n000911 Reis 500 g 2.00\nTotal 5.50\n4 Artikel")
    assert rows(result) == [
        ("Flocken", 200, "g", 3.50, False),
        ("Reis", 500, "g", 2.00, False),
    ]
    audit = result["receipt_check"]
    assert audit["counted"] == 2 and audit["printed_count"] == 4
    assert result["catalogue_refs"] == [("000910", 1), ("000911", 1)]
    assert result["receipt_total"] == result["items_total"] == 550
    assert warns(result, "Stückzahl") and warns(result, "Anzahl")
    assert not warns(result, "Bontotal")


def test_pack_size_is_separate_from_number_of_packs_purchased():
    result = receipt("Kefir 6 x 125 g 4.20\n3 x 1.10\nOel 2 dl 3.30\nTotal 7.50\n4 Artikel", shop="Coop")
    assert rows(result) == [("Kefir", 750, "g", 4.20, False), ("Oel", 6, "dl", 3.30, False)]
    assert result["receipt_check"]["counted"] == 4
    assert "catalogue_refs" not in result
    assert not result["warnings"]


def test_weight_details_are_bound_to_the_previous_verified_amount():
    result = receipt("""
        Trauben 2.51
        0.625 kg x 4.02 CHF/kg
        Pflaumen 2.40
        0.500 kg x 9.90 CHF/kg
        Kiwi 0.80
        Total 5.71
    """)
    assert rows(result) == [
        ("Trauben", 0.625, "kg", 2.51, False),
        ("Pflaumen", 1, "Stk", 2.40, False),
        ("Kiwi", 1, "Stk", 0.80, False),
    ]
    assert warns(result, "Gewicht")
    assert result["receipt_check"]["counted"] == 3


def test_bad_weighed_line_never_imports_the_rate_as_the_paid_amount():
    result = receipt("""
        Fenchel
        0.720 kg x 5.00 CHF/kg 3.60 A
        Sellerie
        0.500 kg x 3.10 CHF/kg 1.50 A
        Total CHF 5.10
    """)
    assert rows(result) == [("Fenchel", 0.72, "kg", 3.60, False)]
    assert result["receipt_total"] == 510 and result["items_total"] == 360
    assert warns(result, "Gewicht") and warns(result, "Bontotal")


@pytest.mark.parametrize(
    "end", ["***Cardholder Receipt***", "Purchase", "TWINT CHF 4.30", "ALDI PREIS 4.30", "Total 4.30"]
)
def test_promotions_after_payment_never_add_positions(end):
    result = receipt(f"Mandelmus 4.30\n{end}\nSonderangebote\n000838 Salz 1.00\nRabatt 20% -0.20")
    assert rows(result) == [("Mandelmus", 1, "Stk", 4.30, False)]
    assert result["receipt_check"]["discount_count"] == 0
    assert result["items_total"] == 430


def test_cash_rounding_is_distinct_from_two_conflicting_totals():
    cash = receipt("Müesli 3.98\nTotal CHF 3.98\nRundung 0.02\nTotal CHF 4.00")
    conflict = receipt("Müesli 3.98\nTotal CHF 3.98\nTotal CHF 4.00")
    assert cash["items_total"] == cash["receipt_total"] == 398
    assert not cash["warnings"]
    assert conflict["receipt_total"] is None and warns(conflict, "Verschiedene")
