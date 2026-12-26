"""Offline checks for household preferences, intentional choices and receipt-derived hints."""

from datetime import date, timedelta

import pytest
from pydantic import ValidationError

import config
import household
import prices
import storage
from household import Context, Profile

TODAY = date(2027, 1, 3)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    for module in (prices, household, storage):
        monkeypatch.setattr(module, "today", lambda: TODAY)
    storage.init()


def register(*names, days=0, kind="receipt"):
    observed = (TODAY - timedelta(days=days)).isoformat()
    rows = [prices.offer(dict(name=name, price=2, observed=observed), "coop", kind) for name in names]
    return storage.register("coop", kind, observed, rows)


def test_opt_in_and_independent_profile_storage():
    assert household.load() == Profile()
    defaults = Profile()
    assert not any(
        (defaults.enabled, defaults.learn, defaults.organic, defaults.swiss, defaults.private_label)
    )
    assert not defaults.brands and not defaults.avoid and not defaults.model
    assert defaults.max_premium == 25
    before = storage.settings()
    profile = Profile(
        enabled=True,
        model="  test/model ",
        organic=True,
        brands=["M-Budget", "m budget", "  Emmi  "],
        avoid=["  Nüsse", "nüsse", "Mandel   Drink"],
        max_premium=0,
    )
    household.save(profile)
    assert household.load() == profile
    assert profile.model == "test/model"
    assert profile.brands == ["M-Budget", "Emmi"] and profile.avoid == ["Nüsse", "Mandel Drink"]
    assert not profile.learn
    assert storage.settings() == before
    assert Profile(max_premium=100).max_premium == 100


@pytest.mark.parametrize(
    "invalid",
    [
        {"learn": "true"},
        {"unknown": True},
        {"brands": [""]},
        {"avoid": ["!@"]},
        {"brands": ["a" * 81]},
        {"avoid": ["n"] * 51},
        {"max_premium": -1},
        {"max_premium": 101},
        {"max_premium": 0.5},
        {"max_premium": True},
    ],
)
def test_invalid_settings(invalid):
    with pytest.raises(ValidationError):
        Profile(**invalid)


def test_manual_choice_survives_learning_off_and_is_scoped_to_one_query():
    household.remember("Voll-Milch", "Erste Wahl")
    household.remember("  Voll  Milch  ", "Emmi  Milch")
    household.remember("Salz", "Meersalz")
    assert household.memory() == [
        {"query": "Salz", "product": "Meersalz"},
        {"query": "Voll Milch", "product": "Emmi Milch"},
    ]
    ctx = Context()
    assert ctx.hints("voll-milch") == ["Emmi Milch"]
    assert ctx.score("voll-milch", "EMMI Milch") == (100, ["Gemerkt"])
    assert ctx.score("Milch", "Emmi Milch") == (0, [])
    assert ctx.score("voll-milch", "Emmi Milchdrink") == (0, [])
    assert ctx.hints("Milch") == []
    household.forget("VOLL-Milch")
    assert Context().hints("Voll Milch") == []
    assert ctx.hints("Voll Milch") == ["Emmi Milch"]
    assert household.memory() == [{"query": "Salz", "product": "Meersalz"}]
    household.save(Profile(swiss=True))
    household.forget(None)
    assert household.memory() == [] and household.load().swiss
    assert storage.settings() == storage.DEFAULTS


def test_invalid_choice_never_replaces_or_deletes_other_products():
    household.remember("Milch", "Vollmilch")
    for bad in ("*", "", "  ", "a" * 121):
        with pytest.raises(ValueError):
            household.remember(bad, "Wasser")
        with pytest.raises(ValueError):
            household.forget(bad)
    for bad in (None, "!", "   ", "x" * 211):
        with pytest.raises(ValueError):
            household.remember("Milch", bad)
    assert household.memory() == [{"query": "Milch", "product": "Vollmilch"}]


def test_manual_choice_compares_unicode_names_without_collapsing_unrelated_scripts():
    household.remember("ご飯", "お米")
    ctx = Context()
    assert ctx.remembered("ご飯", "お米")
    assert not ctx.remembered("牛乳", "お米")
    assert not ctx.remembered("ご飯", "パン")
    assert ctx.hints("牛乳") == []


def test_preferences_are_explicit_and_stack_once_per_category():
    name = "M-Budget Bio Schweizer Vollmilch"
    assert Context().score("Milch", name) == (0, [])
    profile = Profile(organic=True, swiss=True, private_label=True, brands=["M Budget", "Emmi"])
    ctx = Context(profile)
    profile.brands.clear()
    assert ctx.profile.brands == ["M Budget", "Emmi"]
    points, reasons = ctx.score("Milch", name)
    assert points == 20 and len(set(reasons)) == 4
    assert ctx.score("Käse", "Emmi Suisse Emmi")[0] == 10
    assert ctx.score("Käse", "Qualité & Prix Käse")[0] == 5
    assert ctx.score("Käse", "Schweizerischer Käse")[0] == 5
    assert ctx.score("Käse", "Biotin Emminger") == (0, [])
    assert household.load() == Profile()


def test_exclusions_apply_before_manual_and_learned_hints():
    name = "M-Budget Schweizer Bio Vollmilch"
    register(name, "Bio Milch")
    household.remember("Milch", name)
    ctx = Context(Profile(learn=True, organic=True, avoid=["M Budget", "Nüsse", "Ei", "Mandeln"]))
    for product in (name, "Haselnusscreme", "Erdnüsse", "Mandelmus", "Eiernudeln", "Ei", "Freilandeier"):
        assert ctx.blocked(product)
    assert not ctx.blocked("Schweizer Reis")
    assert Context(Profile(avoid=["Milch"])).blocked("Vollmilch")
    assert ctx.score("Milch", name) == (0, [])
    assert ctx.hints("Milch") == ["Bio Milch"]
    assert household.memory() == [{"query": "Milch", "product": name}]


def test_learning_uses_only_confirmed_receipts_within_90_calendar_days():
    register("Frische Karotten", days=89)
    register("Alte Karotten", days=90)
    register("Aktion Karotten", kind="flyer")
    register("Karotten Smoothie")
    storage.store_web("coop", [dict(name="Online Karotten", price=1, url="https://example.org/test")])
    with storage.db() as db:
        orphan = prices.offer(dict(name="Unbestätigte Karotten", price=1), "coop", "receipt")
        storage.insert_prices(db, [orphan])
    assert Context().hints("Rüebli") == []
    assert Context().score("Rüebli", "Frische Karotten") == (0, [])
    ctx = Context(Profile(learn=True))
    assert ctx.hints("Rüebli") == ["Frische Karotten"]
    assert ctx.score("Rüebli", "Frische Karotten") == (5, ["1 Kassenbon"])
    assert ctx.score("Rüebli", "Karotten Smoothie") == (0, [])
    assert ctx.score("Gurken", "Frische Karotten") == (0, [])
    assert household.memory() == []


def test_receipts_count_documents_not_rows_rank_by_frequency_then_recency():
    register("Bio Milch", "BIO-Milch", "Bio Milch", days=14)
    register("Frische Milch", days=7)
    assert Context(Profile(learn=True)).score("Milch", "Bio Milch") == (5, ["1 Kassenbon"])
    for days in range(10, 14):
        register("Bio Milch", days=days)
    register("Alp Milch", days=1)
    register("Senn Milch", days=2)
    register("Hof Milch", days=3)
    household.remember("Milch", "Extra Milch")
    ctx = Context(Profile(learn=True))
    assert ctx.hints("Milch") == ["Extra Milch", "Bio Milch", "Alp Milch", "Senn Milch", "Hof Milch"]
    assert ctx.score("Milch", "Bio Milch") == (20, ["5 Kassenbons"])
    household.remember("Milch", "Bio Milch")
    merged = Context(Profile(learn=True, organic=True))
    assert merged.hints("Milch").count("Bio Milch") == 1
    assert merged.score("Milch", "Bio Milch")[0] == 125


def test_deletion_removes_learned_preference_on_next_snapshot_without_changing_manual_memory():
    household.save(Profile(learn=True))
    household.remember("Milch", "Vollmilch")
    batch = register("Bio Milch")
    initial = Context()
    assert initial.hints("Milch") == ["Vollmilch", "Bio Milch"]
    with storage.db() as db:
        db.execute("DELETE FROM prices WHERE batch=?", (batch,))
        db.execute("DELETE FROM imports WHERE id=?", (batch,))
    assert initial.hints("Milch") == ["Vollmilch", "Bio Milch"]
    assert Context().hints("Milch") == ["Vollmilch"]
    assert Context().score("Milch", "Bio Milch") == (0, [])


def test_no_db_queries_per_candidate(monkeypatch):
    register("Bio Milch")
    ctx = Context(Profile(organic=True, avoid=["Mandel"], learn=True))
    monkeypatch.setattr(storage, "db", lambda: pytest.fail("Per-product database access"))
    for i in range(500):
        assert ctx.score("Milch", f"Bio Milch {i}") == (5, ["Bio im Namen"])
        assert ctx.blocked(f"Mandelmilch {i}")
    assert ctx.hints("Milch") == ["Bio Milch"]
