"""Minimal synthetic copies of the public product payload formats. No network."""

import html
import json
from datetime import date

import httpx
import pytest

from sources import discounters as d


def nuxt(*records):
    table = []

    def encode(value):
        if isinstance(value, dict):
            value = {k: encode(v) for k, v in value.items()}
        if isinstance(value, list):
            value = [encode(x) for x in value]
        table.append(value)
        return len(table) - 1

    for record in records:
        encode(record)
    return f'<script type="application/json" id="__NUXT_DATA__">{json.dumps(table)}</script>'


@pytest.mark.parametrize(
    ("text", "size"),
    [
        ("ca. 900 g, per 100 g", (100, "g")),
        ("2 x 1,5 Liter", (3, "l")),
        ("pro kg", (1, "kg")),
        ("3 Stück", (3, "Stk")),
        ("per Stück", (1, "Stk")),
        ("ungefähr 0.8 kg/Stück", (0.8, "kg")),
        ("750 kg", None),
        ("260-300 g", None),
        ("Frisch", None),
        ("24 Kapseln", (24, "Stk")),
    ],
)
def test_pack_sizes(text, size):
    assert d._size(text) == size


def test_aldi_relevant_not_per_kilo_price():
    meat = dict(
        price=dict(currencyCode="CHF", amount=1790, amountRelevant=1432),
        sku="0000001",
        name="Nierstück",
        brandName="Brand",
        urlSlugText="brand-nierstueck",
        sellingSize="ungefähr 0.8 kg/Stück",
        isRandomWeight=True,
        quantityUnit="kg",
        categories=[dict(name="Fleisch")],
        assets=[dict(url="https://example.org/{width}/{slug}")],
    )
    [row] = d._aldi(nuxt(meat, {**meat, "discontinued": True}, {**meat, "sellingSize": None}))
    assert row["price"] == 14.32 and row["quantity"] == 0.8 and row["unit"] == "kg"
    assert row["category"] == "Fleisch"
    assert row["image"] == "https://example.org/232/brand-nierstueck"
    assert row["url"].endswith("/de/produkt/brand-nierstueck-0000001")


def test_aldi_discovery_ignores_future_and_does_not_send_terms():
    page = """<a href="/de/produkte/brot-backwaren/k/11">
        <a href="/de/produkte/fleisch/k/12">
        <a href="/de/aktionen-und-angebote/2026-02-01">
        <a href="/de/aktionen-und-angebote/2026-02-22">
        <a href="/de/aktionen-und-angebote/2026-02-25">"""
    assert list(d._aldi_pages(page, ["Poulet", "private note"], date(2026, 2, 24))) == [
        "/de/aktionen-und-angebote/2026-02-22",
        "/de/produkte/fleisch/k/12",
        "/de/produkte/brot-backwaren/k/11",
    ]


def test_lidl_plus_separate_and_zurich_validity():
    product = dict(
        fullTitle="Beeren (Aktion nur im Tessin gültig)",
        store=True,
        canonicalUrl="/p/de-CH/test/p1",
        keyfacts=dict(description="<ul><li>Pro 2 x 125 g</li> <li>100 g = 1.20</li></ul>"),
        price=dict(currencyCode="CHF", price=3, oldPrice=3.5),
        lidlPlus=[dict(price=dict(price=2.50, displayedCurrency="CHF"))],
        storeStartDate=1797980400,
        storeEndDate=1798325999,
        renderedTs=1797980888,
    )
    page = '<div data-grid-data="' + html.escape(json.dumps(product)) + '"></div>'
    regular, card = d._lidl(page)
    assert regular["valid_from"] == regular["observed"] == "2026-12-23"
    assert regular["valid_to"] == "2026-12-26"
    assert regular["quantity"] == 250 and regular["unit"] == "g"
    assert regular["price"] == 3 and regular["regular"] == 3.5
    assert card["price"] == 2.5
    assert "Tessin" in regular["condition"] and "Lidl Plus" in card["condition"]


def test_denner_bulk_eggs_comparison_and_dates():
    base = dict(
        name="Mineralwasser",
        sku="1",
        price=3.30,
        insteadPriceFormatted="6.60",
        itemUrl="/de/aktionen/test~p1",
        nameSubline="ohne Kohlensäure, 6 x 1,5 Liter",
        promotionLabel="24.12.–30.12.2026",
        promotionFrom=1798074717,
        promotionTo=1798585200,
    )
    water, eggs, meat = d._denner(
        nuxt(
            base,
            {**base, "name": "Freilandeier", "nameSubline": "10 x 53 g+"},
            {
                **base,
                "name": "Nierstück",
                "nameSubline": "ca. 900 g, per 100 g",
                "footnote": "Konkurrenzvergleich",
            },
            {**base, "isAssortmentPromotion": "true"},
            {**base, "price": 0},
        )
    )
    assert water["quantity"] == 9 and water["unit"] == "l" and water["price"] == 3.3
    assert water["regular"] == 6.60 and water["valid_to"] == "2026-12-30"
    assert water["valid_from"] == "2026-12-24"
    assert eggs["quantity"] == 10 and eggs["unit"] == "Stk"
    assert meat["quantity"] == 100 and meat["regular"] is None


def test_denner_publication_date_is_not_a_special():
    page = nuxt(
        dict(
            name="Die Butter",
            sku="1",
            price=3.95,
            itemUrl="/de/aktionen/test~p1",
            nameSubline="250 g",
            promotionLabel="Ab 24.12.2026",
            promotionFrom=1798074717,
            promotionTo=1798585200,
        )
    )
    [row] = d._denner(page)
    assert row["valid_from"] == "2026-12-24"
    assert not row["promo"] and row["valid_to"] is None


def test_denner_deduplication_keeps_weekly_offer_and_no_private_queries(monkeypatch):
    paths = []
    base = dict(name="Butter", sku="1", price=3.95, itemUrl="/de/aktionen/test~p1", nameSubline="250 g")

    def respond(client, path):
        paths.append(path)
        data = {**base, "itemUrl": base["itemUrl"] + "?variant=" + str(len(paths))}
        if len(paths) == 1:
            data.update(price=2.95, has_discount="true", insteadPriceFormatted="3.95")
        return httpx.Response(
            200, text=nuxt(data), request=httpx.Request("GET", client.base_url.join(path))
        )

    monkeypatch.setattr(httpx.Client, "get", respond)
    monkeypatch.setattr(d.time, "sleep", lambda seconds: None)
    [row] = d.fetch("denner", ["private item"])
    assert row["price"] == 2.95 and row["promo"]
    assert all("private" not in path for path in paths)


def test_denner_weekly_pagination(monkeypatch):
    calls = []
    product = dict(name="Butter", price=3.95, sku="1", nameSubline="250 g", itemUrl="/de/aktionen/test~p1")

    def first_page(client, path):
        stats = dict(currentPage=1, totalPages=3, resultsPerPage=24)
        return httpx.Response(
            200, text=nuxt(product, stats), request=httpx.Request("GET", client.base_url.join(path))
        )

    def more(client, path, json):
        assert path == "/nuxt-api/promotions"
        assert json["hitsPerPage"] == 24
        number = json["page"]
        calls.append(number)
        item = {**product, "itemUrl": f"/de/aktionen/test~p{number}"}
        payload = dict(items=[item], stats=dict(currentPage=number, totalPages=3))
        return httpx.Response(200, json=payload, request=httpx.Request("POST", client.base_url.join(path)))

    monkeypatch.setattr(d, "DENNER_PAGES", ["aktionen/aktuelle-aktionen"])
    monkeypatch.setattr(httpx.Client, "get", first_page)
    monkeypatch.setattr(httpx.Client, "post", more)
    monkeypatch.setattr(d.time, "sleep", lambda seconds: None)
    assert len(d.fetch("denner", [])) == 3
    assert calls == [2, 3]


def test_stop_on_rate_limit(monkeypatch):
    calls = []

    def deny(client, path):
        calls.append(path)
        return httpx.Response(429)

    monkeypatch.setattr(httpx.Client, "get", deny)
    with pytest.raises(RuntimeError):
        d.fetch("denner", [])
    assert calls == ["/de/aktionen/aktuelle-aktionen"]


def test_partial_refresh_keeps_prices_and_informs_household(tmp_path, monkeypatch):
    import config
    import crawler
    import storage

    monkeypatch.setattr(config, "DATA", tmp_path)
    storage.init()
    monkeypatch.setattr(d, "LIDL_CATEGORIES", ("haushalt/h123", "baby-kinder/h456"))
    monkeypatch.setattr(d.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(
        d,
        "_lidl",
        lambda page: [dict(name="Brot", price=2, quantity=1, unit="kg", url="https://www.lidl.ch/brot")],
    )

    def respond(client, path):
        return httpx.Response(
            404 if "baby" in path else 200, request=httpx.Request("GET", client.base_url.join(path))
        )

    monkeypatch.setattr(httpx.Client, "get", respond)
    assert crawler.fetch_one("lidl", []) == 1
    result = next(s for s in storage.overview(storage.records()) if s["shop"] == "lidl")
    assert result["success"] and result["available"] == 1
    assert "Baby & Kinder" in result["error"]
    monkeypatch.setattr(d, "LIDL_CATEGORIES", ("haushalt/h123",))
    assert crawler.fetch_one("lidl", []) == 1
    assert next(s for s in storage.overview(storage.records()) if s["shop"] == "lidl")["error"] is None
