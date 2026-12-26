"""Semantic retrieval through local SQLite, evidence checks and whole-pack pricing."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from unittest.mock import Mock

import pytest

import ai_provider
import config
import household
import matching
import prices
import semantic
import storage

DAY = date(2026, 10, 8)


def offer(name, price=2, *, shop="coop", source="web", quantity=1, unit="l", **extra):
    return prices.offer(
        {
            "price": price,
            "name": name,
            "quantity": quantity,
            "unit": unit,
            "url": "https://shop.example/no-export",
            **extra,
        },
        shop,
        source,
    )


def item(name, quantity=1, unit="l"):
    return {"name": name, "quantity": quantity, "unit": unit}


def classify_everything(model, system, payload):
    if "queries" in payload:
        return {"terms": [""] * len(payload["queries"])}
    return {"items": [{"id": r["id"], "same": list(range(len(r["products"])))} for r in payload["items"]]}


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    for module in (semantic, prices, household, storage):
        monkeypatch.setattr(module, "today", lambda: DAY)
    monkeypatch.setenv("AI_PROVIDER", "openai")
    monkeypatch.setenv("AI_AUTH_MODE", "auto")
    monkeypatch.setenv("AI_BASE_URL", "https://provider.example/v1")
    monkeypatch.setenv("AI_API_KEY", "test-only")
    monkeypatch.setenv("AI_MODELS", "alpha,beta")
    monkeypatch.setenv("AI_MODEL", "alpha")
    monkeypatch.setenv("AI_EMBED_MODEL", "vectors-test")
    monkeypatch.setattr(ai_provider, "chat", Mock(side_effect=classify_everything))
    monkeypatch.setattr(ai_provider, "embed", Mock(side_effect=lambda texts: [[1.0, 0.0] for _ in texts]))
    storage.init()
    household.save(household.Profile(enabled=True))


def test_public_titles_only_and_no_offer_data_written_by_ai():
    household.save(household.Profile(enabled=True, brands=["LocalBrand"], avoid=["Secret"], learn=True))
    household.remember("Milch", "Private Erinnerung")
    receipt = offer("Privater Bon", source="receipt")
    storage.register("coop", "receipt", DAY.isoformat(), [receipt])
    offers = [
        offer("Vollmilch", 9.87),
        offer("Vollmilch", 8.76, shop="migros"),
        receipt,
        offer("Privater Flyer", source="flyer"),
        offer("Nur mit Karte", condition="Karte"),
        offer("Abgelaufen", observed=(DAY - timedelta(days=4)).isoformat()),
        offer("Zukunft", valid_from=(DAY + timedelta(days=1)).isoformat()),
    ]
    assert semantic.resolve(["Milch"], offers)["status"] == "ready"
    ai_provider.embed.assert_called_once_with(["Milch", "Vollmilch"])
    ai_provider.chat.assert_called_once()
    model, _, payload = ai_provider.chat.call_args.args
    assert model == "alpha" and payload == {
        "items": [{"id": 0, "query": "Milch", "products": ["Vollmilch"]}]
    }
    assert [row["name"] for row in storage.records()] == ["Privater Bon"]


def test_cache_hit_reprices_packs_and_invalidates_changed_catalogue(monkeypatch):
    terms = ["Milch"]
    offers = [offer("Vollmilch")]
    assert semantic.resolve(terms, offers)["status"] == "ready"
    latest = [offer("Vollmilch", 1.75, quantity=750, unit="ml")]
    assert semantic.resolve(terms, latest)["status"] == "cached"
    result = prices.plan([item("Milch", 2)], latest, matcher=matching.Matcher(terms))
    assert result["total"] == 525 and result["rows"][0]["best"]["packs"] == 3
    assert ai_provider.chat.call_count == ai_provider.embed.call_count == 1
    latest.append(offer("Bio Vollmilch"))
    assert semantic.resolve(terms, latest)["status"] == "ready"
    assert ai_provider.embed.call_args.args[0] == ["Bio Vollmilch"]
    assert semantic.resolve(terms, latest[::-1])["status"] == "cached"
    stamp = semantic.time.time()
    monkeypatch.setattr(semantic.time, "time", lambda: stamp + 8 * 86400)
    assert semantic.resolve(terms, latest)["status"] == "ready"
    assert ai_provider.chat.call_count == 3 and ai_provider.embed.call_count == 2
    monkeypatch.setattr(semantic.time, "time", lambda: stamp + 31 * 86400)
    assert semantic.resolve(terms, latest)["status"] == "ready"
    assert ai_provider.embed.call_count == 3


def test_opt_out_and_model_and_provider_cache_isolation(monkeypatch):
    terms, offers = ["Milch"], [offer("Vollmilch")]
    semantic.resolve(terms, offers)
    for profile in (household.Profile(), household.Profile(enabled=True, model="not-allowed")):
        household.save(profile)
        assert semantic.cached(terms, profile) == {}
        assert semantic.resolve(terms, offers)["status"] == "off"
        assert matching.Matcher(terms).check("Milch", offers[0])["match"] == "Regeln"
    assert ai_provider.chat.call_count == ai_provider.embed.call_count == 1
    household.save(household.Profile(enabled=True, model="beta"))
    assert semantic.resolve(terms, offers)["status"] == "ready"
    assert ai_provider.chat.call_args.args[0] == "beta" and ai_provider.embed.call_count == 1
    assert semantic.resolve(terms, offers, channel="online")["status"] == "ready"
    assert semantic.resolve(terms, offers)["status"] == "cached"
    monkeypatch.setenv("AI_EMBED_MODEL", "other-embeddings")
    assert semantic.resolve(terms, offers)["status"] == "ready"
    monkeypatch.setenv("AI_BASE_URL", "https://other.example/v1")
    assert semantic.resolve(terms, offers)["status"] == "off"
    household.save(household.Profile(enabled=True, model="beta"))
    assert semantic.resolve(terms, offers)["status"] == "ready"
    assert ai_provider.chat.call_count == 5 and ai_provider.embed.call_count == 3
    monkeypatch.delenv("AI_API_KEY")
    assert semantic.resolve(terms, offers)["status"] == "off"


def test_duplicate_requests_are_coalesced():
    def run(_):
        return semantic.resolve(["Milch"], [offer("Milch")])["status"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(run, range(2))) == ["cached", "ready"]
    assert ai_provider.chat.call_count == ai_provider.embed.call_count == 1


def test_cost_budgets_cover_many_queries_and_bound_candidates():
    queries = [f"Produkt{i}" for i in range(46)]
    offers = [offer(f"{q} Variante {n}") for q in queries for n in range(12)]
    result = semantic.resolve(["", "  ", *queries, *queries], offers)
    assert result == {"status": "ready", "count": 40, "embedded": True}
    assert ai_provider.embed.call_count <= 4
    assert all(len(call.args[0]) <= 64 for call in ai_provider.embed.call_args_list)
    inputs = [text for call in ai_provider.embed.call_args_list for text in call.args[0]]
    assert len(inputs) == len(set(inputs)) <= 256
    assert set(queries[:40]) <= set(inputs) and not set(queries[40:]).intersection(inputs)
    assert ai_provider.chat.call_count == 4
    prompts = [call.args[2]["items"] for call in ai_provider.chat.call_args_list]
    assert all(len(batch) <= 10 for batch in prompts)
    for batch in prompts:
        for r in batch:
            assert len(r["products"]) <= 10
            assert prices.matches(r["query"], r["products"][0])


def test_cooldown_and_literal_fallback(monkeypatch):
    stamp = semantic.time.time()
    ai_provider.chat.side_effect = ai_provider.ProviderError("unstable")
    for term in ("Milch", "Mehl"):
        assert semantic.resolve([term], [offer(term)])["status"] == "fallback"
    assert ai_provider.chat.call_count == ai_provider.embed.call_count == 1
    assert (
        prices.plan([item("Milch")], [offer("Milch")], matcher=matching.Matcher(["Milch"]))["total"] == 200
    )
    monkeypatch.setattr(semantic.time, "time", lambda: stamp + 125)
    ai_provider.chat.side_effect = classify_everything
    ai_provider.embed.side_effect = ai_provider.ProviderError("embedding unavailable")
    assert semantic.resolve(["Mehl"], [offer("Mehl")]) == {"status": "ready", "count": 1, "embedded": False}
    assert ai_provider.chat.call_count == 2


def test_alias_expansion_and_semantic_matches_use_only_original_prices(monkeypatch):
    monkeypatch.setenv("AI_EMBED_MODEL", "")
    query = "Getränk aus Hafer"
    offers = [offer("Hafermilch", 2.55, quantity=1.5)]
    ai_provider.chat.side_effect = [
        {"terms": ["Hafermilch"]},
        {"items": [{"id": 0, "same": [0], "price": 0.01, "quantity": 100, "url": "https://wrong.invalid"}]},
    ]
    semantic.resolve([query], offers)
    ai_provider.embed.assert_not_called()
    assert semantic.expand([query]) == [query, "Hafermilch"]
    actual = prices.plan([item(query, 2)], offers, matcher=matching.Matcher([query]))
    pick = actual["rows"][0]["best"]
    assert pick["match"] == "KI-Zuordnung" and pick["url"] == offers[0]["url"]
    assert (pick["packs"], pick["quantity"], pick["total"]) == (2, 1.5, 510)
    household.save(household.Profile(enabled=False))
    assert semantic.expand([query]) == [query]
    assert prices.plan([item(query, 2)], offers, matcher=matching.Matcher([query]))["count"] == 0


def test_no_model_urls_or_queries_from_other_channels():
    terms = ["Korn", "Sirup", "Getreide", "Rüeblitorte"]
    ai_provider.chat.side_effect = [
        {
            "terms": [
                "https://example.invalid",
                " Milch\n",
                "Ein sehr langer mehrteiliger Suchbegriff",
                "Karotten",
            ]
        },
    ]
    semantic.resolve(terms, [])
    assert semantic.expand(terms) == [*terms, "Karotten"]
    assert semantic.resolve(terms, [], channel="online")["status"] == "ready"
    ai_provider.chat.assert_called_once()


@pytest.mark.parametrize(
    "item_data",
    [
        None,
        [],
        [None],
        [{"id": True, "same": [0]}],
        [{"id": -1, "same": [0]}],
        [{"id": 1, "same": [0]}],
        [{"id": 0, "same": 1}],
        [{"id": 0, "same": [False]}],
        [{"id": 0, "same": [1]}],
        [{"id": 0, "same": [-1]}],
        [{"id": 0, "same": [0, 0]}],
        [{"id": 0, "same": [0], "reject": [0]}],
        [{"id": 0, "unknown": [0]}],
    ],
)
def test_invalid_classifications_ignored(item_data):
    ai_provider.chat.side_effect = [{"items": item_data}]
    assert semantic.resolve(["Milch"], [offer("Milch")])["status"] == "fallback"
    assert not semantic.cached(["Milch"], household.load())


def test_duplicate_query_ids_cannot_override_other_decisions():
    ai_provider.chat.side_effect = [{"items": [{"id": 0, "same": [0]}, {"id": 0, "reject": [0]}]}]
    terms = ["Milch", "Butter"]
    assert semantic.resolve(terms, [offer(q) for q in terms])["status"] == "fallback"
    assert not semantic.cached(terms, household.load())


def test_out_of_order_rows_use_each_querys_own_product_indices():
    terms = ["Milch", "Butter"]
    products = [offer(term) for term in terms]

    def respond(model, system, payload):
        prompts = payload["items"]
        return {
            "items": [
                {"id": row["id"], "same": [row["products"].index(row["query"])]}
                for row in reversed(prompts)
            ]
        }

    ai_provider.chat.side_effect = respond
    semantic.resolve(terms, products)
    rules = semantic.cached(terms, household.load())
    for term in terms:
        assert rules[term]["products"] == {term: "same"}


def test_embeddings_add_semantic_neighbor_without_automatically_buying_it():
    offers = [offer(f"Alfa Sorte {n}") for n in range(40)] + [offer("Kakao", 1)]
    terms = ["Alfa", "Kakao"]
    ai_provider.embed.side_effect = lambda texts: [
        [1.0, 0.0] if text in terms else [0.0, 1.0] for text in texts
    ]
    semantic.resolve(terms, offers)
    matcher = matching.Matcher(terms)
    assert "Kakao" in matcher.extras("Alfa")
    assert matcher.check("Alfa", offers[-1])["confidence"] == "prüfen"
    assert prices.plan([item("Alfa")], offers, matcher=matcher)["total"] == 200


@pytest.mark.parametrize("wrong", [None, "Milch", [], ["Milch", "Butter"]])
def test_invalid_alias_response_stops_before_embeddings(wrong):
    ai_provider.chat.side_effect = [{"terms": wrong}]
    query = ["Noch unbekannt"]
    assert semantic.resolve(query, [offer("Milch")])["status"] == "fallback"
    ai_provider.embed.assert_not_called()
    assert semantic.expand(query) == query


def test_opt_out_during_aliases_prevents_sending_further_texts():
    def opt_out(*_):
        household.save(household.Profile(enabled=False))
        return {"terms": ["Milch"]}

    ai_provider.chat.side_effect = opt_out
    assert semantic.resolve(["Milch für den Kaffee"], [offer("Milch")])["status"] == "off"
    ai_provider.embed.assert_not_called()
    ai_provider.chat.assert_called_once()


def test_stop_additional_classifications_when_model_changes():
    def switch_model(*args):
        household.save(household.Profile(enabled=True, model="beta"))
        return classify_everything(*args)

    ai_provider.chat.side_effect = switch_model
    terms = [f"Korn{i}" for i in range(12)]
    assert semantic.resolve(terms, [offer(q) for q in terms])["status"] == "off"
    ai_provider.chat.assert_called_once()
    assert not semantic.cached(terms, household.load())


def test_stop_between_embedding_batches_when_disabled():
    def disable_after_first_batch(texts):
        household.save(household.Profile())
        return [[1.0, 0.0] for _ in texts]

    ai_provider.embed.side_effect = disable_after_first_batch
    queries = [f"Korn{i}" for i in range(10)]
    products = [offer(f"{term} Marke {n}") for term in queries for n in range(12)]
    assert semantic.resolve(queries, products)["status"] == "off"
    ai_provider.embed.assert_called_once()
    assert len(ai_provider.embed.call_args.args[0]) == 64
    ai_provider.chat.assert_not_called()


def test_channel_specific_rejection_takes_precedence_over_local_evidence():
    query = "Vollmilch"
    products = [offer("Schweizer Vollmilch")]
    ai_provider.chat.side_effect = [
        {"items": [{"id": 0, "same": [0]}]},
        {"items": [{"id": 0, "reject": [0]}]},
    ]
    semantic.resolve([query], products)
    semantic.resolve([query], products, channel="online")
    assert matching.Matcher([query]).check(query, products[0])["match"] == "Regeln + KI"
    assert not matching.Matcher([query], channel="online").check(query, products[0])
    assert ai_provider.embed.call_count == 1


def test_substitution_and_rejection_never_become_automatic_choices():
    query = "Milch"
    products = [offer("Milch Marke A", 4), offer("Milch Marke B", 1), offer("Milch Marke C", 2)]
    household.save(household.Profile(enabled=True, brands=["Marke B"]))

    def classify(model, system, payload):
        names = payload["items"][0]["products"]
        a, b, c = [names.index(p["name"]) for p in products]
        return {"items": [{"id": 0, "same": [a], "alternative": [b], "reject": [c]}]}

    ai_provider.chat.side_effect = classify
    semantic.resolve([query], products)
    matcher = matching.Matcher([query])
    result = prices.plan([item(query)], products, matcher=matcher)
    assert result["total"] == result["lowest"] == 400 and result["premium"] == 0
    direct, replacement = prices.comparison(item(query), products, matcher=matcher, suggestions=True)
    assert direct["match"] == "Regeln + KI"
    assert replacement["match"] == "Ersatzvorschlag" and replacement["confidence"] == "prüfen"
    assert replacement["total"] == 100
    assert prices.plan([item(query)], products[1:], matcher=matcher)["count"] == 0
    assert matcher.check(query, offer(products[2]["name"], source="receipt"))["match"] == "Regeln"


@pytest.mark.parametrize(
    ("query", "name"),
    [
        ("Kaffee gemahlen", "Paprika gemahlen"),
        ("Milch laktosefrei", "Butter laktosefrei"),
        ("Lachs", "Katzenfutter mit Lachs"),
        ("Milch", "Milch Schokolade"),
        ("Bio Milch", "Vollmilch"),
        ("Vollmilch", "Magermilch"),
        ("Kaffee gemahlen", "Kaffeebohnen"),
        ("Reis", "Äpfel"),
    ],
)
def test_same_cannot_bypass_product_constraints(query, name):
    offers = [offer(name, unit="kg")]
    assert semantic.resolve([query], offers)["status"] == "ready"
    plan = prices.plan([item(query, unit="kg")], offers, matcher=matching.Matcher([query]))
    assert plan["count"] == 0 and plan["rows"][0]["best"] is None


def test_frozen_delivery_flag_overrides_claim_of_fresh_product():
    product = dict(offer("Lachsfilets", unit="kg"), delivery_note="Tiefgekühlt")
    queries = ["Lachs frisch", "Lachs tiefgekühlt"]
    semantic.resolve(queries, [product])
    matcher = matching.Matcher(queries)
    assert not matcher.check(queries[0], product)
    assert matcher.check(queries[1], product)


def test_manual_mapping_enables_a_substitute_but_exclusion_still_wins():
    name = "Mandelmilch Classic"
    query = "Pflanzliche Alternative"
    products = [offer(name)]
    ai_provider.chat.side_effect = [{"terms": [""]}, {"items": [{"id": 0, "alternative": [0]}]}]
    semantic.resolve([query], products)

    def plan():
        return prices.plan([item(query)], products, matcher=matching.Matcher([query]))

    assert plan()["count"] == 0
    household.remember(query, name)
    assert plan()["rows"][0]["best"]["match"] == "Gemerkt"
    household.save(household.Profile(enabled=True, avoid=["Mandeln"]))
    assert plan()["count"] == 0


def test_preference_ceiling_uses_whole_basket_and_route_costs():
    household.save(household.Profile(enabled=True, organic=True, max_premium=25))
    items = [item("Milch"), item("Butter", 250, "g")]
    products = [
        offer("Milch", 2),
        offer("Bio Milch", 1.25, quantity=0.5, shop="migros"),
        offer("Butter", 2, quantity=250, unit="g"),
    ]
    queries = [row["name"] for row in items]
    semantic.resolve(queries, products)
    matcher = matching.Matcher(queries)
    affordable = prices.plan(items, products, fee=50, matcher=matcher)
    assert (affordable["total"], affordable["lowest"], affordable["premium"]) == (500, 400, 100)
    assert affordable["rows"][0]["best"]["packs"] == 2
    expensive = prices.plan(items, products, fee=51, matcher=matcher)
    assert expensive["total"] == 400 and expensive["premium"] == 0
    assert expensive["rows"][0]["best"]["name"] == "Milch"
    assert len(expensive["groups"]) == 1
    above_cap = offer("Bio Milch", 1.26, quantity=0.5)
    best, other = prices.comparison(items[0], [products[0], above_cap], matcher=matcher)
    assert best["total"] == 200 and other["over_budget"] and other["preference"] == 0


def test_only_available_compatible_units_and_current_prices_can_win():
    query = "Milch"
    products = [
        offer(query, 0.99, source="receipt"),
        offer(query, 0.90, unit="kg"),
        offer(query, 1.10, condition="Ab 3 Stück"),
        offer(query, 1.30, observed=(DAY - timedelta(days=3)).isoformat()),
        offer(query, 2.15),
        offer(query, 1.60, shop="migros"),
    ]
    semantic.resolve([query], products)
    matcher = matching.Matcher([query])
    selected = prices.plan([item(query)], products, matcher=matcher, enabled=["coop"])
    assert selected["total"] == 215
    none = prices.plan([item(query)], products[:4], matcher=matcher)
    assert not none["count"] and none["rows"][0]["past"]["status"] == "receipt"


def test_per_wash_only_when_count_is_explicit():
    products = [dict(offer("Waschmittel", 8.40), pack_label="28 WG"), offer("Waschmittel 1.5 l", 9.90)]
    by_count, by_volume = prices.comparison(
        item("Waschmittel"), products, matcher=matching.Matcher(["Waschmittel"])
    )
    assert by_count["per_wash"] == 30 and "per_wash" not in by_volume
