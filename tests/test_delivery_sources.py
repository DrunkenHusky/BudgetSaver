"""Offline contract tests for anonymous, read-only Swiss delivery quotes."""

import json

import httpx
import pytest

from sources import delivery as d

DAY = "2025-02-02"
SLOT = {
    "warehouseId": 8,
    "deliveryRequestKey": "key",
    "eComZipCode": "5013",
    "start": "2025-02-03T16:30:00",
    "end": "2025-02-03T21:00:00",
}
STOCK = {"warehouseId": 8, "productId": 12345, "quantity": 6, "quantityV2": 3}
OFFER = {
    "channel": {"offerType": "ONLINE", "warehouseId": 8},
    "displayPrice": True,
    "price": {"effectiveValue": 3.70, "multiplier": 2},
    "quantity": "2 × 1 l",
    "maxOrderableQuantity": 12,
    "maxOrderableQuantityV2": 6,
}
CARD = {
    "title": "Vollmilch",
    "offer": OFFER,
    "productAvailability": "ONLINE_AND_INSTORE",
    "migrosId": "204003200000",
    "migrosOnlineId": "12345",
}
COOP = {
    "code": "1111",
    "title": "Vollmilch",
    "available": True,
    "purchasable": True,
    "content": "2",
    "contentUnit": "l",
    "price": {"value": 3.5},
    "maxQuantity": 12,
}


def mock_shop(monkeypatch, respond):
    client = httpx.Client
    monkeypatch.setattr(
        d.httpx,
        "Client",
        lambda **kw: client(transport=httpx.MockTransport(respond), **kw),
    )
    monkeypatch.setattr(d.time, "sleep", lambda _: None)


def test_migros_delivery_flow(monkeypatch):
    def respond(req):
        if req.url.path.endswith("/guest"):
            assert req.method == "GET" and "leshopch" not in req.headers
            return httpx.Response(200, headers={"leshopch": "guest"})
        assert req.headers["leshopch"] == "guest"
        if req.url.path.endswith("/fulfilment-selection"):
            assert req.method == "GET" and req.url.params["zipCode"] == "5013"
            return httpx.Response(200, json=SLOT)
        assert req.method == "POST"
        body = json.loads(req.content)
        if req.url.path.endswith("/products/search"):
            assert (body["storeType"], body["warehouseId"], body["query"]) == (
                "ONLINE",
                8,
                "Vollmilch",
            )
            item = {"type": "PRODUCT", "id": 66}
            return httpx.Response(200, json={"items": [item, item, {"type": "CATEGORY", "id": 77}]})
        if req.url.path.endswith("/product-cards"):
            assert body == {
                "offerFilter": {"storeType": "ONLINE", "warehouseId": 8},
                "productFilter": {"uids": [66]},
            }
            return httpx.Response(200, json=[CARD], headers={"Date": "Sat, 01 Feb 2025 23:15:00 GMT"})
        assert req.url.path.endswith("/stocks")
        assert body == {
            "warehouseId": 8,
            "deliveryRequestKey": "key",
            "migrosOnlineIds": [12345],
        }
        return httpx.Response(200, json=[STOCK])

    mock_shop(monkeypatch, respond)
    [row] = d.fetch("migros", ["Vollmilch", "  Vollmilch "], "5013")
    assert (row["product_id"], row["postcode"], row["warehouse_id"]) == (
        "12345",
        "5013",
        8,
    )
    assert row["url"].endswith("/de/product/204003200000") and row["observed"] == DAY
    assert (row["quantity"], row["unit"], row["price"], row["max_packs"]) == (
        2,
        "l",
        3.70,
        3,
    )
    assert row["stock_checked"] and row["delivery_start"] == SLOT["start"]
    assert row["delivery_end"] == SLOT["end"] and "guest" not in str(row)


@pytest.mark.parametrize(
    "changes",
    [
        {"eComZipCode": "8001"},
        {"isLocationGuessed": True},
        {"cooperative": "national"},
        {"start": None},
        {"deliveryRequestKey": None},
        {"warehouseId": None},
    ],
)
def test_migros_unconfirmed_delivery_rejected(monkeypatch, changes):
    def respond(req):
        if req.url.path.endswith("/guest"):
            return httpx.Response(200, headers={"leshopch": "guest"})
        assert req.url.path.endswith("/fulfilment-selection")
        return httpx.Response(200, json=dict(SLOT, **changes))

    mock_shop(monkeypatch, respond)
    with pytest.raises(ValueError, match="PLZ"):
        d.fetch("migros", ["Vollmilch"], "5013")


@pytest.mark.parametrize(
    ("card", "stock", "slot"),
    [
        (CARD, None, SLOT),
        (CARD, dict(STOCK, quantityV2=0), SLOT),
        (CARD, dict(STOCK, warehouseId=7), SLOT),
        (dict(CARD, productAvailability="INSTORE_ONLY"), STOCK, SLOT),
        (
            dict(
                CARD,
                offer=dict(OFFER, channel={"offerType": "INSTORE", "warehouseId": 8}),
            ),
            STOCK,
            SLOT,
        ),
        (dict(CARD, offer=dict(OFFER, maxOrderableQuantityV2=0)), STOCK, SLOT),
        (
            dict(CARD, offer=dict(OFFER, isNotMorningDeliverable=True)),
            STOCK,
            dict(SLOT, start=DAY + "T09:00:00"),
        ),
        (
            dict(CARD, undeliverabilities=["WEEKDAYS_MORNING"]),
            STOCK,
            dict(SLOT, start=DAY + "T09:00:00"),
        ),
        (dict(CARD, undeliverabilities=["OTHER"]), STOCK, SLOT),
    ],
)
def test_migros_unavailable(card, stock, slot):
    assert not list(d._migros_product(card, stock, slot, DAY))


def test_migros_online_only_variable_and_legacy_limits():
    offer = dict(OFFER, quantity="450–550 g", maxOrderableQuantity=5, maxOrderableQuantityV2=None)
    product = dict(CARD, productAvailability="ONLINE_ONLY", migrosId=None, offer=offer)
    [row] = d._migros_product(product, dict(STOCK, quantityV2=None), SLOT, DAY)
    assert row["url"].endswith("/de/product/mo/12345")
    assert row["max_packs"] == 2 and row["variable_weight"]
    assert (row["pack_label"], row["quantity"], row["unit"]) == ("450–550 g", 500, "g")


def test_migros_conditional_and_unconditional_packs():
    offer = dict(
        OFFER,
        promotionPrice={"effectiveValue": 3, "multiplier": 2},
        promotionDateRange={"startDate": DAY, "endDate": "2025-02-09"},
        badges=[{"type": "PERCENTAGE_PROMOTION"}],
    )
    [row] = d._migros_product(dict(CARD, offer=offer), STOCK, SLOT, DAY)
    assert (row["price"], row["regular"], row["condition"], row["valid_from"]) == (
        3,
        3.70,
        None,
        DAY,
    )
    offer["badges"].append({"type": "MINIMUM_PIECES", "description": "Ab 2 Stück"})
    sale, normal = d._migros_product(dict(CARD, offer=offer), STOCK, SLOT, DAY)
    assert sale["condition"] == "Ab 2 Stück" and sale["valid_to"] == "2025-02-09"
    assert normal["price"] == 3.70 and not normal["condition"] and not normal["promo"]


def test_coop_online_only_anonymous_search(monkeypatch):
    def respond(req):
        assert req.method == "GET" and req.url.path.endswith("/search/Vollmilch")
        assert req.url.params["query"] == "availableOnline:true"
        assert "5013" not in str(req.url) and "leshopch" not in req.headers
        offer = dict(COOP, onlyOnlinePromotion=True, originalPrice={"value": 4})
        return httpx.Response(
            200,
            json={"products": [offer, offer, dict(offer, title="Mandeldrink", code="3")]},
        )

    mock_shop(monkeypatch, respond)
    [row] = d.fetch("coop", ["Vollmilch"], "5013")
    assert (row["price"], row["promo"], row["regular"], row["condition"]) == (
        3.5,
        True,
        4,
        None,
    )
    assert row["product_id"] == "1111" and row["max_packs"] == 12
    assert row["postcode"] is None and not row["stock_checked"] and row["delivery_start"] is None


@pytest.mark.parametrize(
    "changes",
    [
        {"available": False},
        {"available": None},
        {"purchasable": False},
        {"isRetailOnlyProduct": True},
        {"availabilityUnknown": True},
        {"reasonNotAvailable": "SOLD_OUT"},
        {"maxQuantity": 0},
        {"deliveryRestrictionMessagesActive": True},
    ],
)
def test_coop_ineligible(changes):
    assert not list(d._coop_product(dict(COOP, **changes), DAY))


def test_coop_conditional_discount_and_measurements():
    offer = dict(COOP, amountToAdd=2, conditionalPromotionCodes=["123"])
    [standard] = d._coop_product(offer, DAY)
    assert not standard["promo"] and standard["price"] == 3.5
    sale, normal = d._coop_product(dict(offer, originalPrice={"value": 4}), DAY)
    assert sale["price"] == 3.5 and sale["condition"] == "Ab 2 Stück"
    assert normal["price"] == 4 and not normal["condition"]
    [tabs] = d._coop_product(
        dict(COOP, title="Tabs für Geschirrspülmaschine", content="30", contentUnit="WG"),
        DAY,
    )
    assert (tabs["quantity"], tabs["unit"]) == (30, "Stk")
    [weight] = d._coop_product(
        dict(
            COOP,
            title="Bananen ca. 1.2 kg",
            content="1.2",
            contentUnit="kg",
            salesUnit="KGM",
        ),
        DAY,
    )
    assert weight["variable_weight"] and weight["quantity"] == 1.2


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(429),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json={}),
    ],
)
def test_interrupted_comparison_does_not_return_partial_data(monkeypatch, response):
    def respond(req):
        if req.url.path.endswith("/Vollmilch"):
            return httpx.Response(200, json={"products": [COOP]})
        return response

    mock_shop(monkeypatch, respond)
    with pytest.raises(RuntimeError, match="nicht abrufbar") as error:
        d.fetch("coop", ["Vollmilch", "privat"], "5013")
    assert "privat" not in str(error.value)


def test_empty_search_and_input_bounds(monkeypatch):
    mock_shop(monkeypatch, lambda req: httpx.Response(200, json={"products": []}))
    assert d.fetch("coop", ["Bananen"], "5013") == []
    assert d.fetch("migros", ["  ", ".", ".."], "5013") == []
    with pytest.raises(ValueError, match="PLZ"):
        d.fetch("coop", ["Bananen"], "0123")
    with pytest.raises(ValueError, match="Lieferdienst"):
        d.fetch("lidl", ["Bananen"], "5013")
    assert len(d._queries([str(i) for i in range(100)])) == d.MAX_TERMS


def test_similar_names_in_unrelated_categories():
    assert not d._relevant({"name": "Lachs", "category": "Katzenfutter"}, ["Lachs"])
    assert not d._relevant({"name": "Pouletbrust", "category": "Charcuterie Geflügel"}, ["Pouletbrust"])
    assert not d._relevant({"name": "Brot", "category": "Backmischungen"}, ["Brot"])
    assert d._relevant({"name": "Lachs", "category": "Fisch"}, ["Lachs"])


def test_frozen_categories_marked_in_addition_to_delivery_limits():
    card = dict(CARD, breadcrumb=[{"name": "Tiefkühlprodukte"}, {"name": "Fisch"}])
    [migros] = d._migros_product(card, STOCK, SLOT, DAY)
    assert migros["category"] == "Fisch" and migros["delivery_note"] == "Tiefgekühlt"
    product = dict(
        COOP,
        categoryPathForTracking="lebensmittel/tiefgekuehlt/fisch",
        deliveryRestrictionMessages=["Nur Di.–Sa."],
    )
    [coop] = d._coop_product(product, DAY)
    assert coop["delivery_note"] == "Tiefgekühlt · Nur Di.–Sa."


@pytest.mark.parametrize("stock", [[], [STOCK]])
def test_migros_partial_stock_failure_is_not_reported_as_empty(monkeypatch, stock):
    def respond(req):
        if req.url.path.endswith("/guest"):
            return httpx.Response(200, headers={"leshopch": "guest"})
        if req.url.path.endswith("/fulfilment-selection"):
            return httpx.Response(200, json=SLOT)
        if req.url.path.endswith("/search"):
            return httpx.Response(200, json={"items": [{"type": "PRODUCT", "id": n} for n in [1, 2]]})
        if req.url.path.endswith("/product-cards"):
            return httpx.Response(200, json=[CARD, dict(CARD, migrosOnlineId="222")])
        assert req.url.path.endswith("/stocks")
        return httpx.Response(200, json=stock)

    mock_shop(monkeypatch, respond)
    with pytest.raises(RuntimeError, match="Lagerbestände"):
        d.fetch("migros", ["Vollmilch"], "5013")


def test_avoid_baby_meals_and_prepared_foods_for_generic_names():
    assert not d._relevant({"name": "Vollmilch Ofenfleischkäse", "category": "Fleischkäse"}, ["Vollmilch"])
    assert not d._relevant({"name": "Spaghetti Bolognese", "category": "Menüs"}, ["Spaghetti"])
    assert not d._relevant({"name": "Reis", "category": "Reiswaffeln"}, ["Reis"])
    assert d._relevant({"name": "Spaghetti Bolognese", "category": "Menüs"}, ["Spaghetti Bolognese"])
