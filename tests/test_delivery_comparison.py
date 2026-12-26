"""Offline tests for one-shop delivery, using real SQLite and a synthetic catalogue."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Event

import pytest
from pydantic import ValidationError

import config
import delivery
import prices
import shipping
import storage

PLZ = "5013"
MILK = {"name": "Vollmilch", "quantity": 10.1, "unit": "l"}
RICE = {"name": "Reis", "quantity": 20, "unit": "kg"}
URL = {"coop": "https://www.coop.ch/de/p/", "migros": "https://www.migros.ch/de/product/"}


def product(shop, number, price, item=MILK, **kwargs):
    return {**item, "quantity": 1, "url": URL[shop] + str(number), "price": price, **kwargs}


class FakeCatalogue:
    def __init__(self):
        self.clock = datetime(2026, 12, 20, 12, 0, tzinfo=config.TZ)
        self.rows = {
            "migros": [product("migros", 1, 1.70), product("migros", 2, 4.50, RICE)],
            "coop": [product("coop", 1, 1.50), product("coop", 2, 5, RICE)],
        }
        self.calls = []
        self.gate = Event()
        self.gate.set()

    def fetch(self, shop, terms, postcode):
        self.calls.append((shop, tuple(terms), postcode))
        if not self.gate.wait(timeout=5):
            raise TimeoutError("Test fixture did not release worker")
        rows = self.rows[shop]
        if isinstance(rows, Exception):
            raise rows
        if shop == "migros":
            return [{"postcode": postcode, **row} for row in rows]
        return rows

    def await_workers(self):
        for _, job in list(delivery._active.values()):
            job.result(timeout=5)


@pytest.fixture
def fake(tmp_path, monkeypatch):
    fixture = FakeCatalogue()
    monkeypatch.setattr(config, "DATA", tmp_path)
    for module in (delivery, prices, shipping, storage):
        monkeypatch.setattr(module, "today", lambda: fixture.clock.date())
    for module in (delivery, storage):
        monkeypatch.setattr(module, "now", lambda: fixture.clock)
    monkeypatch.setattr(delivery.catalog, "fetch", fixture.fetch)
    monkeypatch.setattr(delivery, "_active", {})
    storage.init()
    with ThreadPoolExecutor(max_workers=2) as pool:
        monkeypatch.setattr(delivery, "_pool", pool)
        try:
            yield fixture
        finally:
            fixture.gate.set()


def compare(items=(MILK, RICE), *, postcode=PLZ, live=True, refresh=False, **kwargs):
    opts = delivery.Options(postcode=postcode, **kwargs)
    return delivery.compare(list(items), opts, live=live, refresh=refresh, block=True)


def test_whole_packs_shipping_range_and_store_delta(fake):
    storage.store_web("aldi", [dict(MILK, quantity=1, price=1.80, url="https://example.org/milk")])
    storage.store_web("lidl", [dict(RICE, quantity=1, price=4, url="https://example.org/rice")])
    storage.save("config", {**storage.settings(), "fee": 250})
    result = compare(coop_slot=500, additional={"migros": 2000})
    assert result["local"]["complete"] and result["local"]["total"] == 10230
    assert result["currency"] == "CHF" and result["amounts"] == "Rappen"
    assert result["postcode"] == PLZ and result["requested"] == 2
    m = result["online"]["migros"]
    assert m["eligible"] and m["postcode_checked"] and m["subtotal"] == 10870
    assert [r["selected"]["packs"] for r in m["lines"]] == [11, 20]
    assert (m["shipping"], m["additional"], m["surcharge"], m["total"]) == (790, 2000, None, None)
    assert (m["total_min"], m["total_max"]) == (13660, 13860)
    assert (m["delta_min"], m["delta_max"]) == (3430, 3630)
    c = result["online"]["coop"]
    assert c["eligible"] and not c["postcode_checked"]
    assert (c["subtotal"], c["surcharge"], c["total"]) == (11650, 500, 12940)
    assert c["delta_min"] == c["delta_max"] == 2710
    assert result["unavailable"][0]["shop"] == "aldi"
    assert {row["shop"] for row in storage.records()} == {"lidl", "aldi"}


def test_welcome_applies_to_migros_only_and_lower_price_has_negative_delta(fake):
    storage.store_web("aldi", [dict(RICE, quantity=1, price=6, url="https://example.org/rice")])
    fake.rows["migros"] = [product("migros", 1, 5, RICE)]
    online = compare([RICE], first_order=True, migros_slot=0)["online"]
    assert online["migros"]["total"] == 10000
    assert online["migros"]["delta_min"] == online["migros"]["delta_max"] == -2000
    assert online["coop"]["total"] == 10790 and online["coop"]["delta_min"] == -1210


def test_missing_item_suppresses_payable_total_and_delta(fake):
    fake.rows["coop"] = [product("coop", 1, 10)]
    result = compare()
    assert not result["local"]["complete"]
    assert result["local"]["missing"] == ["Vollmilch", "Reis"]
    c = result["online"]["coop"]
    assert c["count"] == 1 and c["subtotal"] == 11000 and c["shortfall"] == 0
    assert c["lines"][1]["selected"] is None
    assert not c["complete"] and not c["eligible"]
    assert c["total"] is c["total_min"] is c["total_max"] is None
    m = result["online"]["migros"]
    assert m["eligible"] and m["delta_min"] is m["delta_max"] is None


def test_pack_selection_and_additional_charges_do_not_bypass_minimum(fake):
    fake.rows["migros"] = [product("migros", 1, 4.90, RICE), product("migros", "mo/2", 5, RICE)]
    m = compare([RICE], additional={"migros": 2000})["online"]["migros"]
    assert m["complete"] and not m["eligible"]
    assert m["subtotal"] == 9800 and m["shortfall"] == 100 and m["total"] is None
    chosen = {"migros": {0: {"url": URL["migros"] + "mo/2", "extra": 1}}}
    m = compare([RICE], live=False, choices=chosen, delivery_pass=True)["online"]["migros"]
    pick = m["lines"][0]["selected"]
    assert (pick["packs"], pick["extra"], pick["total"]) == (21, 1, 10500)
    assert m["eligible"] and m["total"] == m["subtotal"] == 10500
    assert len(fake.calls) == 2
    with pytest.raises(ValueError, match="Auswahl"):
        compare([RICE], live=False, choices={"migros": {0: {"url": URL["migros"] + "3"}}})


def test_only_live_unconditional_matching_offers_from_correct_shop(fake):
    valid = product("coop", 1, 2.50, pack_label="1 l", delivery_note="Abends")
    fake.rows["coop"] = [
        valid,
        {**valid, "price": 3.00},
        product("migros", 3, 0.10),
        product("coop", 4, 0.10, condition="Supercard"),
        product("coop", 5, 0.10, valid_to="2026-12-19"),
        product("coop", 6, 0.10, valid_from="2026-12-21"),
        product("coop", 7, 0.10, observed="2026-12-21"),
        product("coop", 8, 0.10, name="Ziegen Milch"),
        product("coop", 9, 0.10, unit="kg"),
        product("coop", 10, 0.10, max_packs=10),
        product("coop", 11, 0),
        product("coop", 12, 0.10, url="https://example.org/13"),
        {},
    ]
    c = compare([MILK])["online"]["coop"]["lines"][0]
    assert len(c["choices"]) == 1
    assert c["selected"]["cents"] == 250
    assert (c["selected"]["delivery_note"], c["selected"]["pack_label"]) == ("Abends", "1 l")


def test_repeated_lines_share_stock_and_query_without_duplicate_orders(fake):
    fake.rows["migros"] = [
        product("migros", 1, 5, RICE, max_packs=20),
        product("migros", 2, 7, RICE, max_packs=20),
    ]
    fake.rows["coop"] = [product("coop", 1, 5, RICE, max_packs=39)]
    rows = [RICE, dict(RICE, name="  Reis  ")]
    result = compare(rows, delivery_pass=True)["online"]
    assert result["migros"]["total"] == 24000
    assert [r["selected"]["cents"] for r in result["migros"]["lines"]] == [500, 700]
    assert result["coop"]["count"] == 1 and not result["coop"]["eligible"]
    assert sorted(fake.calls) == [(s, ("Reis",), PLZ) for s in ("coop", "migros")]
    with pytest.raises(ValueError, match="Bestelllimit|Lagerbestand"):
        compare(rows, choices={"migros": {0: {"url": URL["migros"] + "1", "extra": 1}}})


def test_cache_scopes_by_postcode_not_quantity_and_expires(fake):
    empty = compare(live=False)
    assert not fake.calls and all(o["status"] == "empty" for o in empty["online"].values())
    compare()
    compare([RICE, dict(MILK, quantity=1)], refresh=True)
    assert len(fake.calls) == 2
    compare(postcode="5012")
    assert sorted(fake.calls) == sorted(
        (shop, ("Reis", "Vollmilch"), postcode) for shop in ("migros", "coop") for postcode in (PLZ, "5012")
    )
    fake.clock += timedelta(minutes=5)
    compare(refresh=True)
    assert len(fake.calls) == 6
    fake.clock += timedelta(hours=3)
    assert compare(live=False)["online"]["coop"]["status"] == "empty"
    compare()
    assert len(fake.calls) == 8
    fake.clock = fake.clock.replace(hour=23, minute=55)
    compare()
    fake.clock += timedelta(minutes=10)
    assert compare(live=False)["online"]["migros"]["status"] == "empty"


def test_simultaneous_requests_reuse_workers_and_never_mix_postcodes(fake):
    fake.gate.clear()
    opts = delivery.Options(postcode=PLZ)
    for live in (True, True, False):
        data = delivery.compare([MILK], opts, live=live)
        assert all(row["status"] == "loading" for row in data["online"].values())
    other = delivery.compare([MILK], delivery.Options(postcode="5012"), live=True)
    assert all(row["status"] == "error" for row in other["online"].values())
    fake.gate.set()
    fake.await_workers()
    assert len(fake.calls) == 2
    assert compare([MILK], live=False)["online"]["migros"]["status"] == "ready"
    assert compare([MILK], live=False, postcode="5012")["online"]["migros"]["status"] == "empty"


def test_errors_are_local_to_one_shop_and_retry_after_cooldown(fake, caplog):
    fake.rows["migros"] = ValueError("PLZ unavailable private-detail")
    data = compare()["online"]
    assert data["coop"]["eligible"] and data["migros"]["status"] == "error"
    assert "PLZ" in data["migros"]["error"]
    assert "private-detail" not in repr(data) + caplog.text
    compare(refresh=True)
    assert len(fake.calls) == 2
    fake.clock += timedelta(minutes=5)
    fake.rows["migros"] = []
    fixed = compare()["online"]["migros"]
    assert len(fake.calls) == 3 and fixed["status"] == "ready" and fixed["count"] == 0


def test_current_list_settings_and_auto_refresh(fake):
    storage.save("config", {**storage.settings(), "active": "own"})
    with storage.db() as db:
        db.executemany(
            "INSERT INTO items(list,name,quantity,unit,done) VALUES ('own',?,?,?,?)",
            [("Reis", 20, "kg", 0), ("Vollmilch", 10, "l", 1)],
        )
    delivery.scheduled()
    assert not fake.calls
    start = delivery.compare_current(
        delivery.Request(postcode=PLZ, auto=True, delivery_pass=True, additional={"coop": 2000})
    )
    fake.await_workers()
    prefs = delivery.preferences()["settings"]
    assert prefs == {"postcode": PLZ, "auto": True, "delivery_pass": True}
    assert start["requested"] == 1 and start["list"] == "own"
    poll = delivery.Request(postcode=PLZ, action="poll", basket=start["basket"])
    assert delivery.compare_current(poll)["online"]["coop"]["status"] == "ready"
    assert delivery.preferences()["settings"] == prefs
    with storage.db() as db:
        db.execute("UPDATE items SET quantity=21 WHERE list='own' AND done=0")
    with pytest.raises(ValueError, match="geändert"):
        delivery.compare_current(poll)
    with pytest.raises(ValueError):
        delivery.compare_current(delivery.Request(postcode=PLZ, action="adjust"))
    fake.clock += timedelta(hours=4)
    delivery.scheduled()
    fake.await_workers()
    assert len(fake.calls) == 4 and all(args[1:] == (("Reis",), PLZ) for args in fake.calls)


def test_bad_inputs_never_trigger_fetch(fake):
    for kwargs in (
        {"postcode": "0137"},
        {"postcode": PLZ, "coop_slot": 100},
        {"postcode": PLZ, "choices": {"coop": {0: {"url": "x", "extra": 51}}}},
    ):
        with pytest.raises(ValidationError):
            delivery.Options(**kwargs)
    for rows in ([], [MILK] * 201, [dict(MILK, name=f"Artikel{i}") for i in range(41)]):
        with pytest.raises(ValueError):
            compare(rows)
    for kwargs in ({"additional": {"coop": -1}}, {"delivery_pass": True, "first_order": True}):
        with pytest.raises(ValueError):
            compare(**kwargs)
    assert not fake.calls


def test_reject_wrong_warehouse_location_and_missing_migros_postcode(fake):
    fake.rows["migros"] = [
        product("migros", 1, 1, RICE, postcode="5012"),
        product("migros", 2, 2, RICE, postcode=None),
        product("migros", 3, 6, RICE, postcode=PLZ),
    ]
    fake.rows["coop"] = [
        product("coop", 1, 1, RICE, postcode="5012"),
        product("coop", 2, 6, RICE, postcode=None),
    ]
    result = compare([RICE])["online"]
    for shop in result.values():
        assert shop["eligible"] and shop["subtotal"] == 12000
        assert len(shop["lines"][0]["choices"]) == 1
    assert result["migros"]["postcode_checked"] and not result["coop"]["postcode_checked"]


def test_cached_fulfilment_window_expires_before_three_hour_ttl(fake):
    start = fake.clock + timedelta(minutes=5)
    end = fake.clock + timedelta(minutes=30)
    fake.rows["migros"] = [
        product(
            "migros",
            3,
            6,
            RICE,
            delivery_start=start.isoformat(),
            delivery_end=end.isoformat(),
            stock_checked=True,
        )
    ]
    first = compare([RICE])["online"]["migros"]
    assert first["eligible"] and first["delivery_end"] == end.isoformat()
    fake.clock = end + timedelta(seconds=1)
    stale = compare([RICE], live=False)["online"]
    assert stale["migros"]["status"] == "empty"
    assert stale["coop"]["status"] == "ready"
    assert len(fake.calls) == 2


@pytest.mark.parametrize("index", [-1, 1, 100])
def test_out_of_range_edits_rejected_before_retrieval(fake, index):
    with pytest.raises(ValueError):
        compare([RICE], choices={"migros": {index: {"url": URL["migros"] + "2"}}})
    assert not fake.calls
