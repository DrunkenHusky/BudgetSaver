"""Offline catalogue contracts with minimal synthetic products."""

import json

import httpx
import pytest

from sources import supermarkets as s

DAY = "2025-02-02"


@pytest.mark.parametrize(
    ("text", "size"),
    [
        ("6 x 1,5 Liter", (9, "l")),
        ("10×65ml", (650, "ml")),
        ("2x\u00a0150 g", (300, "g")),
        ("1 Stk.", (1, "Stk")),
        ("600 Gramm", (600, "g")),
        ("24 Rol", (24, "Stk")),
        ("2 x 30 Kapseln", (60, "Stk")),
        ("8 + 2 Kapseln", (10, "Stk")),
    ],
)
def test_amounts(text, size):
    assert s._size(text) == size


def test_coop_pack_price_vs_unit_price_and_availability():
    item = dict(
        code="112",
        title="Wasser 6 x 1,5 l",
        content="9",
        contentUnit="l",
        price={"value": 3},
        basePrice={"value": 0.33},
        originalPrice={"value": 4},
    )
    row = s._coop(item, DAY)
    assert (row["quantity"], row["unit"], row["price"], row["regular"]) == (9, "l", 3, 4)
    assert row["url"] == "https://www.coop.ch/de/p/112"
    assert row["promo"] and not row["condition"]
    assert s._coop(dict(item, available=False), DAY) is None
    assert s._coop(dict(item, price={"value": 3, "currencyIso": "EUR"}), DAY) is None
    assert s._coop(dict(item, onlyOnlinePromotion=True), DAY)["condition"] == "Nur online"


def test_coop_multibuy_does_not_lower_single_price():
    item = dict(
        code="9",
        title="Avocado",
        content="1",
        contentUnit="ST",
        price={"value": 2},
        amountToAdd=2,
        hasPromotion=True,
        listPromotions=["30% ab 2"],
        conditionalPromotionCodes=["123"],
    )
    row = s._coop(item, DAY)
    assert row["price"] == 2 and not row["promo"]


def test_migros_unconditional_and_multibuy():
    offer = dict(
        price=dict(effectiveValue=1.50),
        quantity="250g",
        promotionPrice=dict(effectiveValue=1),
        promotionDateRange=dict(startDate=DAY, endDate="2025-02-09"),
    )
    product = dict(
        title="Quark",
        migrosId="22",
        offer=offer,
        imageTransparent={"url": "https://image.migros.ch/d/{stack}/test.png"},
    )
    [row] = s._migros(product, DAY)
    assert row["price"] == 1 and row["regular"] == 1.50 and row["promo"]
    assert row["valid_from"] == DAY and row["valid_to"] == "2025-02-09"
    assert "{stack}" not in row["image"]
    offer["badges"] = [dict(type="MINIMUM_PIECES", description="Ab 2 Stück")]
    deal, regular = s._migros(product, DAY)
    assert deal["condition"] == "Ab 2 Stück"
    assert regular["price"] == 1.50 and not regular.get("condition")
    assert s._migros(dict(product, offer={"price": {"displayUnitPrice": False}}), DAY) == []


def test_ottos_minimum_order_and_no_competitor_discount():
    item = dict(
        url="/test/p/123",
        purchasable=True,
        name="Saft 33 cl",
        price=dict(value=1.25),
        competitionPrice=dict(value=2.25),
        minOrderQty=6,
        minOrderPrice=dict(value=7.50),
    )
    data = dict(
        cache=dict(
            page=dict(
                pagination={},
                products=[
                    item,
                    dict(item, stock={"stockLevelStatus": "outOfStock"}),
                ],
            )
        )
    )
    page = '<script id="ng-state" type="application/json">' + json.dumps(data) + "</script>"
    [row] = s._otto_page(page, DAY)
    assert (row["quantity"], row["unit"], row["price"]) == (198, "cl", 7.50)
    assert not row["promo"] and row["regular"] is None
    assert row["url"] == "https://www.ottos.ch/de/test/p/123"
    sale = s._ottos(dict(item, insteadOfPrice=dict(value=2)), DAY)
    assert sale["regular"] == 12 and sale["promo"]


def test_ottos_delay_and_categories_not_search(monkeypatch):
    calls, waits = [], []
    monkeypatch.setattr(s.time, "sleep", waits.append)

    def respond(request):
        calls.append(request.url)
        return httpx.Response(200, text='<script id="ng-state">{}</script>')

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        assert not list(s._collect_ottos(client, ["Vollmilch", "privat"]))
    assert len(calls) == 4 and waits == [10, 10, 10]
    assert all("privat" not in str(url) and "/c/" in url.path for url in calls)


def test_stop_on_rate_limit(monkeypatch):
    requests = []

    def limit(client, method, url, **kwargs):
        requests.append(url)
        return httpx.Response(429, request=httpx.Request(method, url))

    monkeypatch.setattr(httpx.Client, "request", limit)
    with pytest.raises(httpx.HTTPStatusError):
        s.fetch("coop", ["Milch", "Käse"])
    assert len(requests) == 1


def test_anon_migros_fetch_even_without_list(monkeypatch):
    calls = []

    def get(client, url, **kwargs):
        calls.append(url)
        if url.endswith("/guest"):
            return httpx.Response(200, headers={"leshopch": "guest-session"})
        assert kwargs["headers"]["leshopch"] == "guest-session"
        if url.endswith("/promotion/search"):
            return httpx.Response(200, json={"items": [{"id": 77, "type": "PRODUCT"}]})
        assert kwargs["json"]["productFilter"]["uids"] == [77]
        return httpx.Response(
            200,
            json=[
                dict(
                    title="Milch", migrosId="777", offer=dict(price=dict(effectiveValue=1.5), quantity="1l")
                )
            ],
            headers={"Date": "Sat, 01 Feb 2025 23:15:00 GMT"},
        )

    monkeypatch.setattr(s, "_request", get)
    monkeypatch.setattr(s.time, "sleep", lambda _: None)
    [row] = s.fetch("migros", [])
    assert len(calls) == 3
    assert row["observed"] == DAY and row["price"] == 1.5 and row["quantity"] == 1


def test_empty_catalogue_raises(monkeypatch):
    monkeypatch.setattr(s, "_request", lambda *a, **kw: httpx.Response(200, json={"products": []}))
    with pytest.raises(ValueError, match="Keine Preise"):
        s.fetch("coop", [])
