"""Upload regressions. All examples are synthetic, with independently specified totals."""

import runpy
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import config
import documents
import prices
import storage


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "")
    monkeypatch.setenv("RAPPEN_AUTO", "0")


def receipt(text):
    return documents.extract(text.encode(), "test.txt", "receipt")


def test_high_resolution_read_of_small_receipt():
    with patch(
        "documents._ocr_pass", return_value="2x Milk 3.40 CHF\n4x Bread 20.00 CHF\nTOTAL: 23.40 CHF"
    ) as read:
        raw, _ = documents._receipt_ocr(Image.new("L", (380, 520)))
    assert read.call_count == 1 and read.call_args.args[0].size == (760, 1040)
    d = receipt(raw)
    assert d["receipt_total"] == d["items_total"] == 2340
    assert [(o["name"], o["quantity"]) for o in d["items"]] == [("Milk", 2), ("Bread", 4)]


@pytest.mark.parametrize(
    "second, expected",
    [
        ("Butter 1.00\nTOTAL CHF 1.00", "Butter"),
        ("Gouda 1.25", "Brot"),
        ("", "Brot"),
    ],
)
def test_keep_better_read(monkeypatch, second, expected):
    monkeypatch.setattr(documents, "_languages", lambda: ["eng"])
    frame = Image.new("L", (750, 900))
    monkeypatch.setattr(documents, "_ocr", lambda im: "Brot 2.40\nMilch 1.50")
    monkeypatch.setattr(documents.receipt_scan, "rectify", lambda im: frame)
    monkeypatch.setattr(documents, "_ocr_pass", lambda im: second)
    assert documents._receipt_ocr(frame)[0].startswith(expected)


@pytest.mark.parametrize(
    "total", ["Total CHF 24.37", "Totale 24,37", "Zu bezahlen 24.37", "Summe: 24.37 CHF"]
)
def test_stop_after_printed_total(total):
    d = receipt(
        f"Milch 3.5% 1L 2.20 2.6%\n{total}\nRundung -0.02\nTotal CHF 24.35\nBar 50.00\nRetour 25.65\nMonnaie rendue 25.65\nMWST Netto Total\n2.6% 19.95 20.47"
    )
    assert d["items_total"] == 220
    assert d["receipt_total"] == 2437
    assert d["items"][0]["name"] == "Milch 3.5%"
    assert not d["items"][0]["promo"]


def test_discounts_do_not_look_like_products():
    d = receipt("Brot 5.05\nCOUPON -2.00\nTOTAL CHF 3.05")
    assert d["items_total"] == 505 and d["receipt_total"] == 305
    assert len(d["items"]) == 1
    assert receipt("Milch 1.50\nTotal 1.50\nTotal 3.00")["receipt_total"] is None


@pytest.mark.parametrize(
    "line,qty,price",
    [
        ("0.850 kg x 4.90/kg 4.17 2.6%", 0.85, 4.17),
        ("1.100 kg x 5.9@ CHF/kg 6.49 B", 1.1, 6.49),
        ("@.750 kg x 5.40 CHF/kg 4.05 B", 0.75, 4.05),
        ("2.500 kg x 6.25 15.63 2.6%", 2.5, 15.63),
    ],
)
def test_weighed(line, qty, price):
    d = receipt("Birnen\n" + line)
    (row,) = d["items"]
    assert (row["name"], row["quantity"], row["unit"], row["price"]) == ("Birnen", qty, "kg", price)


@pytest.mark.parametrize(
    "line",
    [
        "@.750 kg x 5.40 CHF/kg 4.07 B",
        "1.100 kg x 5.9@ CHF/kg 6.40 B",
        "0.350 kg x 3.15/keq dO ace",
        "2.50 kg x 6.25/kg",
    ],
)
def test_do_not_charge_kilo_rate_for_unreadable_weights(line):
    d = receipt("Migros\n03.02.2026\nApfel\n" + line)
    assert not d["items"] and d["warnings"]


def test_printed_amount_column_wins_over_attributes():
    data = receipt(
        "Artikel Menge Total CHF\nEier Freiland 70g+ 12 Stk 9.50 A\nWC Papier 9x120 Blatt 9 Stk 10.50 A\n6 x Haferdrink 6 l 17.70 A\nTotal CHF 37.70"
    )
    assert [(r["quantity"], r["unit"]) for r in data["items"]] == [(12, "Stk"), (9, "Stk"), (6, "l")]
    assert data["items_total"] == data["receipt_total"] == 3770
    assert "70g+" in data["items"][0]["name"]


@pytest.mark.parametrize(
    "line,name,qty,unit",
    [
        ("☐ 2 x 500 g Spaghetti", "Spaghetti", 1000, "g"),
        ("Butter 2x125g", "Butter", 250, "g"),
        ("1½ kg Äpfel", "Äpfel", 1.5, "kg"),
        ("1/2 Liter Milch", "Milch", 0.5, "l"),
        ("2 dl Milch, Buttermilch oder Joghurt", "Milch", 2, "dl"),
        ("50 - 100 g Gruyère AOP, gerieben", "Gruyère AOP", 100, "g"),
        ("3 Eier, verquirlt", "Eier", 3, "Stk"),
        ("1,25 l Wasser", "Wasser", 1.25, "l"),
        ("2 TL Backpulver", "Backpulver", 1, "Stk"),
        ("1. Rüebli", "Rüebli", 1, "Stk"),
    ],
)
def test_list(line, name, qty, unit, monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "never-contact")
    with patch("documents._ollama") as ai:
        d = documents.extract(line.encode(), "liste.txt", "list")
        ai.assert_not_called()
    assert d["items"] == [dict(name=name, quantity=qty, unit=unit)]


def test_no_guessing_payments_or_buying_checked_items():
    raw = "Einkaufsliste\n☑ Butter\n[x] Milch\nBrot 4.95\nTotal CHF 4.95\n1/0 l Wasser\nSalz, Pfeffer, Muskatnuss"
    data = documents.extract(raw.encode(), "liste.txt", "list")
    assert [r["name"] for r in data["items"]] == ["Salz", "Pfeffer", "Muskatnuss"]
    assert data["warnings"]
    data = documents.extract(b"Mehl\n" * 110, "liste.txt", "list")
    assert len(data["items"]) == 100 and data["warnings"]


def test_landing_in_local_list_only_after_explicit_confirmation(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    app = runpy.run_path(str(config.ROOT / "app.py"))["app"]
    with TestClient(app, base_url=config.ORIGIN, headers={"X-Rappen": "1"}) as c:
        upload = "/api/extract?kind=list"
        assert c.post(upload).status_code == 401
        assert c.post("/api/items/import").status_code == 401
        assert c.post(
            "/api/login",
            json=dict(
                username="Testfamilie",
                password="Nur-fuer-Tests",
                setup_code=(tmp_path / "setup-code").read_text().strip(),
            ),
        ).is_success
        storage.replace_orbit([dict(name="Milch", unit="l", quantity=1, remote="abc")])
        storage.save("config", dict(storage.settings(), active="orbit"))
        orbit = storage.items("orbit")
        rows = c.post(upload, files={"file": ("list.txt", b"2 x 500 g Mehl\n3 Eier")}).json()["items"]
        assert not storage.items("own") and storage.settings()["active"] == "orbit"
        endpoint = "/api/items/import"
        assert c.post(endpoint, json=dict(items=[*rows, {"name": "Salz", "price": 10}])).status_code == 422
        assert not storage.items("own")
        assert c.post(endpoint, json=dict(items=rows)).json() == {"added": 2}
        assert storage.settings()["active"] == "own" and len(storage.items()) == 2
        assert storage.items("orbit") == orbit and not storage.records()
        assert c.get("/api/coach").json()["receipts"] == 0


@pytest.mark.parametrize(
    "q,wrong",
    [
        ("Salz", "Knusprige Waffeln mit Meersalz"),
        ("Vollrahm", "Halbrahm"),
        ("Rahm", "Saurer Halbrahm"),
        ("Gurken", "Living Seeds Salatgurke"),
        ("Knoblauch", "Sardellenfilets Knoblauch"),
    ],
)
def test_ingredient_is_not_a_meal(q, wrong):
    assert not prices.matches(q, wrong)


def test_fruit_does_not_match_drink():
    assert (
        prices.price_for(
            dict(name="Zitrone", unit="Stk", quantity=1), dict(unit="ml", quantity=500, cents=69)
        )
        is None
    )


def test_gram_confirmation_requires_independent_evidence(monkeypatch):
    monkeypatch.setattr(documents, "_languages", lambda: ["deu", "eng"])
    first = "Butter 250 9 2.80\nÄpfel 300 9 4.30\nBirnen 500 9 2.40"
    second = "Butter 250g 2.80\nÄpfel 300 g 4.40\nBirnen 400 g 2.40"
    monkeypatch.setattr(documents, "_ocr_pass", lambda im, language=None: second if language else first)
    assert documents._ocr(Image.new("L", (820, 320))) == first.replace("250 9", "250 g")
