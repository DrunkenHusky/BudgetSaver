"""Single-provider home delivery. Never mix a delivery listing with in-store observations."""

import hashlib
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timedelta
from threading import Lock
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

import matching
import prices
import semantic
import shipping
import storage
from config import now, today
from sources import delivery as catalog

PROVIDERS = ("migros", "coop")
PRODUCT_LINK = {
    "migros": re.compile(r"https://www\.migros\.ch/de/product/(?:mo/)?[0-9]+"),
    "coop": re.compile(r"https://www\.coop\.ch/de/p/[0-9]+"),
}
MAX_TERMS = 40
COOLDOWN = timedelta(minutes=5)
CACHE_TTL = timedelta(hours=3)
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="delivery")
_lock = Lock()
_active = {}


class Pick(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(max_length=180)
    extra: int = Field(default=0, ge=0, le=50)


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid")
    postcode: str = Field(pattern=r"^[1-9][0-9]{3}$")
    migros_slot: Literal[0, 100, 200] | None = None
    coop_slot: Literal[0, 500] = 0
    delivery_pass: bool = False
    first_order: bool = False
    # Optional checkout-specific charges (e.g. a refundable deposit) do not count toward minimum spend.
    additional: dict[Literal["migros", "coop"], int] = Field(default_factory=dict)
    choices: dict[Literal["migros", "coop"], dict[int, Pick]] = Field(default_factory=dict)
    auto: bool = False


class Request(Options):
    action: Literal["compare", "refresh", "poll", "adjust", "cached", "resolve"] = "compare"
    basket: str | None = Field(None, max_length=64)


def preferences():
    settings = storage.settings("delivery", {})
    return dict(
        settings=settings, max_terms=MAX_TERMS, shops={s: shipping.terms(s) for s in (*PROVIDERS, "aldi")}
    )


def open_rows(group):
    return [{k: r[k] for k in ("name", "quantity", "unit")} for r in storage.items(group) if not r["done"]]


def _fingerprint(items):
    return hashlib.sha256(json.dumps(items, sort_keys=True).encode()).hexdigest()


def _read(key):
    with storage.db() as c:
        row = c.execute("SELECT * FROM delivery_cache WHERE key=?", (key,)).fetchone()
    if not row:
        return None
    stamp = datetime.fromisoformat(row["stamp"])
    if stamp.date() != today() or now() - stamp >= (COOLDOWN if row["error"] else CACHE_TTL):
        return None
    products = json.loads(row["products"])
    current = now()
    for end in {p.get("delivery_end") for p in products} - {None}:
        try:
            deadline = datetime.fromisoformat(end)
        except (ValueError, TypeError):
            return None
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=current.tzinfo)
        if deadline <= current:
            return None
    return dict(stamp=row["stamp"], error=row["error"], products=products)


def _normalize(shop, raw):
    products = []
    for r in raw:
        try:
            if not PRODUCT_LINK[shop].fullmatch(r["url"]):
                continue
            o = prices.offer(r, shop)
            if prices.status(o, today()) != "current":
                continue
            for key in (
                "pack_label",
                "variable_weight",
                "postcode",
                "max_packs",
                "delivery_start",
                "delivery_end",
                "stock_checked",
                "delivery_note",
            ):
                if r.get(key) is not None:
                    o[key] = r[key]
            products.append(o)
        except (ValueError, TypeError, KeyError, OverflowError):
            continue
    return products


def _fetch(key, shop, terms, postcode):
    error = None
    products = []
    try:
        raw = catalog.fetch(shop, semantic.expand(terms), postcode)
        products = _normalize(shop, raw)

    except Exception as exc:
        logging.warning("Liefervergleich %s: %s", shop, type(exc).__name__)
        error = "Online-Abruf fehlgeschlagen. Bitte später erneut versuchen."
        if shop == "migros" and isinstance(exc, ValueError) and "PLZ" in str(exc):
            error = (
                "Für diese PLZ konnte Migros keine Lieferung bestätigen. Bitte PLZ und Liefergebiet prüfen."
            )
    stamp = now()
    with storage.db() as c:
        c.execute("DELETE FROM delivery_cache WHERE stamp<?", ((stamp - CACHE_TTL).isoformat(),))
        c.execute(
            "INSERT OR REPLACE INTO delivery_cache VALUES (?,?,?,?)",
            (key, stamp.isoformat(timespec="seconds"), json.dumps(products), error),
        )
        c.execute(
            "DELETE FROM delivery_cache WHERE key IN (SELECT key FROM delivery_cache ORDER BY stamp DESC LIMIT -1 OFFSET 24)"
        )


def _start(shop, terms, postcode, request, refresh):
    key = _fingerprint([shop, postcode, terms])
    with _lock:
        previous = _active.get(shop)
        if previous and previous[1].done():
            _active.pop(shop)
            if previous[1].exception():
                logging.error("Fehler beim Speichern von Lieferpreisen für %s", shop)
            previous = None
        cached = _read(key)
        if previous and previous[0] == key:
            return key, previous[1], None
        if cached and (not refresh or now() - datetime.fromisoformat(cached["stamp"]) < COOLDOWN):
            return key, None, cached
        if not request:
            return key, None, None
        if previous:
            return (
                key,
                None,
                dict(
                    error="Ein anderer Abruf läuft. Bitte gleich nochmals vergleichen.",
                    products=[],
                    stamp=None,
                ),
            )
        job = _pool.submit(_fetch, key, shop, terms, postcode)
        _active[shop] = (key, job)
        return key, job, None


def _line_choices(item, products, used, matcher):
    choices = {}
    for option in prices.comparison(item, products, matcher=matcher):
        if option["status"] != "current" or option["condition"]:
            continue
        url = option["url"]
        limit = option.get("max_packs")
        if limit is not None and option["packs"] + used.get(url, 0) > limit:
            continue
        choices.setdefault(
            url,
            {
                k: option[k]
                for k in (
                    "name",
                    "match",
                    "confidence",
                    "reasons",
                    "premium",
                    "over_budget",
                    "per_wash",
                    "url",
                    "cents",
                    "quantity",
                    "unit",
                    "packs",
                    "total",
                    "promo",
                    "regular",
                    "observed",
                    "valid_to",
                    "pack_label",
                    "max_packs",
                    "variable_weight",
                    "delivery_note",
                )
                if option.get(k) is not None
            },
        )
        if len(choices) == 8:
            break
    return list(choices.values())


def _basket(shop, items, cache, opts, local):
    products = [
        p
        for p in cache["products"]
        if p.get("postcode") == opts.postcode or (shop == "coop" and p.get("postcode") is None)
    ]
    matcher = matching.Matcher([i["name"] for i in items], channel=shop)
    lines = []
    used = {}
    changes = opts.choices.get(shop, {})
    subtotal = 0
    count = 0
    for i, item in enumerate(items):
        choices = _line_choices(item, products, used, matcher)
        change = changes.get(i)
        chosen = (
            next((o for o in choices if o["url"] == change.url), None)
            if change
            else next(iter(choices), None)
        )
        if change and not chosen:
            raise ValueError("Auswahl nicht mehr verfügbar. Bitte neu vergleichen.")
        if chosen:
            chosen = dict(chosen)
            extra = change.extra if change else 0
            chosen["extra"] = extra
            chosen["packs"] += extra
            chosen["total"] = chosen["packs"] * chosen["cents"]
            url = chosen["url"]
            used[url] = used.get(url, 0) + chosen["packs"]
            if chosen.get("max_packs") is not None and used[url] > chosen["max_packs"]:
                raise ValueError("Bestelllimit oder Lagerbestand für diesen Artikel überschritten.")
            subtotal += chosen["total"]
            count += 1
        lines.append(dict(item=item, selected=chosen, choices=choices))
    fee = shipping.quote(
        shop,
        subtotal,
        slot=opts.migros_slot if shop == "migros" else opts.coop_slot,
        delivery_pass=shop == "migros" and opts.delivery_pass,
        first_order=shop == "migros" and opts.first_order,
    )
    complete = count == len(items) and count > 0
    eligible = complete and fee["eligible"]
    additional = opts.additional.get(shop, 0)
    total_min = fee["total_min"] + additional if eligible else None
    total_max = fee["total_max"] + additional if eligible else None
    # Do not show a subtotal with missing positions as a deliverable checkout total.
    fee = {k: v for k, v in fee.items() if k not in ("total", "total_min", "total_max", "eligible")}
    return dict(
        **fee,
        lines=lines,
        count=count,
        complete=complete,
        eligible=eligible,
        additional=additional,
        total_min=total_min,
        total_max=total_max,
        total=total_min if total_min == total_max else None,
        delta_min=total_min - local["total"] if eligible and local["complete"] else None,
        delta_max=total_max - local["total"] if eligible and local["complete"] else None,
        checked=cache["stamp"],
        postcode_checked=bool(products and all(o.get("postcode") == opts.postcode for o in products)),
        delivery_start=products[0].get("delivery_start") if products else None,
        delivery_end=products[0].get("delivery_end") if products else None,
        status="ready",
    )


def compare(items, opts, *, live=False, refresh=False, block=False, group="input", resolve_ai=False):
    if not items:
        raise ValueError("Es gibt keine offenen Artikel für den Vergleich.")
    if len(items) > 200:
        raise ValueError("Maximal 200 Positionen pro Einkauf.")
    if any(not 0 <= index < len(items) for picks in opts.choices.values() for index in picks):
        raise ValueError("Diese Position gehört nicht zur Einkaufsliste.")
    terms = sorted(set(" ".join(r["name"].split()) for r in items))
    if len(terms) > MAX_TERMS:
        raise ValueError(f"Bitte höchstens {MAX_TERMS} unterschiedliche Artikel vergleichen.")
    if any(not 0 <= n <= 100000 for n in opts.additional.values()):
        raise ValueError("Zusatzkosten zwischen CHF 0 und CHF 1’000 eingeben.")
    if opts.delivery_pass and opts.first_order:
        raise ValueError("Bitte nur einen Migros-Vorteil wählen.")
    started = {s: _start(s, terms, opts.postcode, live, refresh) for s in PROVIDERS}
    running = [j for _, j, _ in started.values() if j]
    if block and running:
        wait(running, timeout=85)
    prefs = storage.settings()
    ai = {}
    if resolve_ai:
        ai["local"] = semantic.resolve(terms, storage.records())
    offline = prices.plan(
        items,
        storage.records(),
        prefs["limit"],
        prefs["fee"],
        prefs["enabled"],
        matcher=matching.Matcher([r["name"] for r in items]),
    )
    local = {k: offline[k] for k in ("count", "subtotal", "fee", "total", "limit", "groups", "baseline")}
    local.update(
        note="Filialschätzung mit den gespeicherten Preisen. Bei Coop dienen Katalogpreise als Näherung.",
        complete=offline["count"] == len(items),
        missing=[r["name"] for r in offline["rows"] if not r["best"]],
    )
    online = {}
    for shop, (key, job, cache) in started.items():
        if job:
            if not job.done():
                online[shop] = dict(status="loading")
                continue
            cache = _read(key)
        if not cache or cache["error"]:
            online[shop] = dict(
                status="error" if cache else "empty",
                error=cache["error"]
                if cache
                else "Noch keine aktuellen Onlinepreise. Bitte Vergleich starten.",
            )
        else:
            if resolve_ai:
                ai[shop] = semantic.resolve(terms, cache["products"], channel=shop)
            online[shop] = _basket(shop, items, cache, opts, local)
    return dict(
        unavailable=[shipping.terms("aldi")],
        ai=ai,
        list=group,
        basket=_fingerprint([group, items]),
        requested=len(items),
        postcode=opts.postcode,
        local=local,
        online=online,
        as_of=today().isoformat(),
        amounts="Rappen",
        currency="CHF",
    )


def compare_current(req):
    group = storage.settings()["active"]
    items = open_rows(group)
    if req.basket and req.basket != _fingerprint([group, items]):
        raise ValueError("Die Einkaufsliste hat sich geändert. Bitte neu vergleichen.")
    if req.action in ("adjust", "poll", "resolve") and not req.basket:
        raise ValueError("Bitte Vergleich starten.")
    live = req.action in ("compare", "refresh")
    result = compare(
        items,
        req,
        live=live,
        refresh=req.action == "refresh",
        group=group,
        resolve_ai=req.action == "resolve",
    )
    if live:
        storage.save("delivery", req.model_dump(include={"postcode", "auto", "delivery_pass"}))
    elif req.action == "adjust":
        saved = storage.settings("delivery", {})
        if saved.get("postcode") == req.postcode and saved.get("delivery_pass") != req.delivery_pass:
            storage.save("delivery", dict(saved, delivery_pass=req.delivery_pass))
    return result


def scheduled():
    saved = storage.settings("delivery", {})
    if not saved.get("auto"):
        return
    rows = open_rows(storage.settings()["active"])
    if not rows or len(rows) > 200:
        return
    terms = sorted(set(" ".join(r["name"].split()) for r in rows))
    if len(terms) <= MAX_TERMS:
        for shop in PROVIDERS:
            _start(shop, terms, saved["postcode"], True, False)
