"""All names and catalogue URLs are artificial. No remote inference."""

import json
from datetime import date

import httpx
import pytest

import ai_provider
import coach_ai
import household
import prices


@pytest.fixture(autouse=True)
def mock(monkeypatch):
    for name in ("AI_PROVIDER", "AI_BASE_URL", "AI_MODEL", "AI_MODELS", "AI_AUTH_MODE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AI_API_KEY", "fake-demo-key")
    monkeypatch.setattr(prices, "today", lambda: date(2026, 1, 20))
    monkeypatch.setattr(household, "memory", list)
    requests, answer = [], {"pairs": [[1, 1]]}

    def respond(request):
        requests.append(request)
        value = json.dumps(answer)
        if request.url.path.endswith("/messages"):
            return httpx.Response(
                200, json={"stop_reason": "end_turn", "content": [{"type": "text", "text": value}]}
            )
        return httpx.Response(200, json={"choices": [{"message": {"content": value}}]})

    original = httpx.Client
    monkeypatch.setattr(
        ai_provider.httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(respond), **kw)
    )
    return requests, answer


def context(**kw):
    return household.Context(household.Profile(enabled=True, **kw))


def buy(name="Fusilli", **changes):
    row = prices.offer(dict(name=name, quantity=1, unit="kg", price=7.75), "coop", "receipt")
    return dict(row, id=7890, batch="private-batch", category="staples") | changes


def offer(name="Hörnli", uid=3409, **changes):
    row = prices.offer(
        dict(name=name, quantity=550, unit="g", price=2.10, url=f"https://example.org/{uid}"), "coop"
    )
    return dict(row, id=uid) | changes


@pytest.mark.parametrize(
    "provider,path", [("openai", "/v1/chat/completions"), ("anthropic", "/v1/messages")]
)
def test_only_closed_labels_and_ephemeral_ids_sent(mock, provider, path, monkeypatch):
    requests, answer = mock
    monkeypatch.setenv("AI_PROVIDER", provider)
    monkeypatch.setenv("AI_MODELS", "custom")
    answer["text"] = "untrusted reply"
    row = buy("Bonfreitext Fusilli 1 kg", condition="Teststatus")
    candidate = offer("Demomarke Hörnli 550 g", delivery_note="Private Zusatzinfo")
    result = coach_ai.suggest([row], [candidate], context(model="custom", avoid=["Unbekannt"]))
    assert len(requests) == 1 and requests[0].url.path == path
    body = json.loads(requests[0].content)
    assert body["model"] == "custom"
    assert json.loads(body["messages"][-1]["content"]) == {
        "groups": [{"id": 1, "name": "Fusilli", "options": [{"id": 1, "name": "Hörnli"}]}]
    }
    assert not any(
        t in str(body)
        for t in (
            "Bonfreitext",
            "Demomarke",
            "Teststatus",
            "Unbekannt",
            "private-batch",
            "coop",
            "2026",
            "7890",
            "3409",
            "775",
            "550",
            "example.org",
            "Zusatzinfo",
        )
    )
    assert result["status"] == "ok" and result["checked"] == 1
    assert result["next_offset"] is None and not result["limited"]
    (suggestion,) = result["suggestions"]
    assert suggestion["receipt"]["id"] == row["id"]
    option = suggestion["option"]
    assert (option["id"], option["packs"], option["total"], option["saving"]) == (3409, 2, 420, 355)
    assert "100 g mehr" in option["caution"] and "Allergene" in option["caution"]
    assert "untrusted reply" not in str(result)
    assert "packs" not in candidate and "option" not in row


def test_opt_in_and_configuration(mock, monkeypatch):
    requests, _ = mock
    assert coach_ai.suggest([buy()], [offer()], household.Context(household.Profile()))["status"] == "off"
    with pytest.raises(ai_provider.ProviderError):
        coach_ai.suggest([buy()], [offer()], context(model="not-configured"))
    monkeypatch.delenv("AI_API_KEY")
    with pytest.raises(ai_provider.ProviderError):
        coach_ai.suggest([buy()], [offer()], context())
    assert not requests


@pytest.mark.parametrize(
    "name,other",
    [
        ("Fusilli", "Penne"),
        ("Spaghetti", "Rigatoni"),
        ("Bio Broccoli", "Naturaplan Blumenkohl"),
        ("Birnen", "Äpfel"),
        ("Magerquark", "Skyr"),
        ("Gouda", "Emmentaler"),
        ("Haferflocken", "Müesli"),
        ("Bürli", "Baguette"),
        ("Rucola", "Nüsslisalat"),
        ("Nektarinen", "Aprikosen"),
    ],
)
def test_different_names_no_shared_words(name, other):
    assert coach_ai.suggest([buy(name)], [offer(other)], context())["suggestions"]


@pytest.mark.parametrize(
    "name,other",
    [
        ("Fusilli", "Fusilli Familie"),
        ("Spaghetti", "Bio Hörnli"),
        ("Bio Fusilli", "Hörnli"),
        ("Vollkorn Fusilli", "Penne"),
        ("Dinkel Fusilli", "Hörnli"),
        ("Glutenfreie Fusilli", "Penne"),
        ("Magerquark laktosefrei", "Skyr"),
        ("Fusilli", "Vegane Hörnli"),
        ("Fusilli", "Hörnli mit Ei"),
        ("Joghurt Nature", "Skyr Vanille"),
        ("Fusilli", "Penne Pesto"),
        ("Fusilli", "Tomaten Penne"),
        ("Fusilli", "Tabletten"),
        ("Fusilli", "Magerquark"),
        ("Fusilli", "Spaghetti Bolognese"),
        ("Granola", "Müesli Haselnuss"),
        ("Broccoli", "TK Blumenkohl"),
        ("Erdbeeren", "Ananas Dose"),
        ("Äpfel", "Orangen Saft"),
        ("Mango", "Orangen Shampoo"),
        ("Mango", "Ananas Scheiben"),
        ("Haferflocken", "Granola Peanut"),
        ("Haferflocken", "Granola Noix"),
        ("Äpfel", "Bananen Quetschie"),
        ("Penne", "Hörnli Babybrei"),
        ("Penne", "Fusilli Katzenfutter"),
        ("Tessinerbrot", "Bauernbrot"),
        ("Bio Penne", "Demeter Fusilli"),
    ],
)
def test_exclusions_and_no_repeated_regular_alternatives(mock, name, other):
    result = coach_ai.suggest([buy(name)], [offer(other)], context())
    assert result["status"] == "empty" and not mock[0]


@pytest.mark.parametrize(
    "profile",
    [
        {"avoid": ["Fusilli"]},
        {"avoid": ["Hörnli"]},
        {"avoid": ["Gluten"]},
        {"avoid": ["Eier"]},
        {"organic": True},
        {"swiss": True},
    ],
)
def test_household_exclusions(mock, profile):
    assert coach_ai.suggest([buy()], [offer()], context(**profile))["status"] == "empty"
    assert not mock[0]


@pytest.mark.parametrize(
    "change",
    [
        {"source": "receipt"},
        {"source": "flyer"},
        {"url": None},
        {"url": "http://example.org"},
        {"id": None},
        {"shop": "aldi"},
        {"condition": "App"},
        {"observed": "2026-01-17"},
        {"promo": True, "observed": "2026-01-19"},
        {"valid_from": "2026-01-21"},
        {"valid_to": "2026-01-19"},
        {"delivery_note": "tiefgekühlt"},
        {"max_packs": 1},
        {"unit": "Stk"},
        {"unit": "ml"},
        {"quantity": 0},
        {"quantity": float("nan")},
        {"quantity": 751},
        {"cents": 388},
    ],
)
def test_cheaper_full_quantity_current_web_only(mock, change):
    assert coach_ai.suggest([buy()], [offer(**change)], context())["status"] == "empty"
    assert not mock[0]


def test_newer_restriction_supersedes_old_price(mock):
    previous = offer(observed="2026-01-19")
    new = dict(previous, id=3540, observed="2026-01-20", condition="Club")
    assert coach_ai.suggest([buy()], [new, previous], context())["status"] == "empty"
    assert not mock[0]


def test_volumes_and_cheapest_variant():
    row = buy("Apfelsaft", unit="l")
    first = offer("Orangensaft", unit="cl", quantity=50)
    cheap = offer("Orangensaft", 3344, unit="ml", quantity=1000, cents=320)
    option = coach_ai.suggest([row], [first, cheap], context())["suggestions"][0]["option"]
    assert option["id"] == 3344 and option["total"] == 320


def test_bad_and_cross_group_ids_are_never_used(mock):
    _, answer = mock
    answer["pairs"] = [
        [1, 2],
        [2, 1],
        [True, 1],
        [1, True],
        [1, 1.0],
        [1, "1"],
        [1, 3409],
        "x",
        {},
        [2, 2],
        [2, 2],
    ]
    result = coach_ai.suggest([buy(), buy("Äpfel")], [offer(), offer("Birnen", 3402)], context())
    (s,) = result["suggestions"]
    assert s["receipt"]["name"] == "Äpfel" and s["option"]["id"] == 3402
    answer["pairs"] = "bad answer"
    with pytest.raises(ai_provider.ProviderError):
        coach_ai.suggest([buy()], [offer()], context())


def test_one_request_per_page_and_no_repetitions(mock):
    requests, _ = mock
    rows = [buy(f"Shop{chr(65 + i)} Fusilli") for i in range(14)] * 2
    catalogue = [offer(label, 500 + i) for i, label in enumerate(coach_ai._POOLS["pasta"].split())]
    first = coach_ai.suggest(rows, catalogue, context())
    assert first["checked"] == 12 and first["next_offset"] == 12 and first["limited"]
    assert len(requests) == 1
    groups = json.loads(json.loads(requests[0].content)["messages"][-1]["content"])["groups"]
    assert len(groups) == 12 and all(len(g["options"]) == 10 for g in groups)
    second = coach_ai.suggest(rows, catalogue, context(), offset=first["next_offset"])
    assert len(requests) == 2 and second["checked"] == 2 and second["next_offset"] is None
