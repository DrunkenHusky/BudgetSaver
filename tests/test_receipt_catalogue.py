"""Receipt evidence must agree independently of language model or shop availability."""

from copy import deepcopy

import pytest

import documents
import prices
from receipt_catalogue import enrich, extract_with_catalogue

SKU = "123456"
URL = f"https://www.aldi-suisse.ch/de/produkt/test-{SKU:0>18}"


def offer(**overrides):
    return dict(
        dict(
            shop="aldi",
            source="web",
            name="Testmarke Apfelschorle",
            url=URL,
            quantity=500,
            unit="ml",
            cents=110,
            valid_from=None,
            valid_to=None,
            promo=False,
            condition=None,
            observed=prices.today().isoformat(),
        ),
        **overrides,
    )


def proposal(**overrides):
    return {
        "items": [dict(dict(name="Apfelschorle", quantity=3, unit="Stk", price=3.30), **overrides)],
        "warnings": [],
    }


@pytest.mark.parametrize("quantity,unit", [(3, "Stk"), (1.5, "l"), (1500, "ml")])
def test_only_matching_multipack_is_completed(quantity, unit):
    d = proposal(quantity=quantity, unit=unit)
    enrich(d, [(SKU, 3)], [offer(), offer()])
    assert d["items"] == [{"name": "Testmarke Apfelschorle", "quantity": 1500, "unit": "ml", "price": 3.30}]
    assert d["catalogue_rows"] == [0] and d["warnings"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"price": 1.10},
        {"promo": True},
        {"quantity": 1},
        {"unit": "kg", "quantity": 1.5},
        {"unit": "l", "quantity": 1.2},
        {"name": "Bio Apfelschorle"},
        {"name": "Bio"},
    ],
)
def test_conflicting_evidence_keeps_raw_item(overrides):
    d = proposal(**overrides)
    original = deepcopy(d)
    enrich(d, [(SKU, 3)], [offer()])
    assert d == original


def test_no_match_without_unique_current_unconditional_local_offer():
    for products in (
        [offer(condition="Kundenkarte")],
        [offer(valid_to="2000-01-01")],
        [offer(observed="2999-01-01")],
        [offer(), offer(quantity=250)],
        [offer(url=URL + "0")],
        [offer(source="receipt")],
        [offer(shop="coop")],
    ):
        d = proposal()
        enrich(d, [(SKU, 3)], products)
        assert d == proposal()


def test_verified_total_preserves_discount_and_sku_without_model(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "test")
    monkeypatch.setattr(documents, "_ollama", lambda *args: pytest.fail("Already reconciled"))
    monkeypatch.setattr("storage.records", lambda: [offer()])
    receipt = b"ALDI\n01.01.2022\n123456 Apfelschorle 0.5l 1.10 A\n345678 Apfel 2.00 A\nRabatt 50% -1.00 A\nTOTAL CHF 2.10"
    d = extract_with_catalogue(receipt, "example.txt", "receipt")
    assert d["items_total"] == d["receipt_total"] == 210
    assert d["receipt_check"]["discount_cents"] == 100
    assert "catalogue_refs" not in d and d["catalogue_rows"] == [0]
    assert not documents._UNCLEAR_PRICE.search(d["text"])
    assert documents._UNCLEAR_PRICE.search("Apfel 1.5l A")
