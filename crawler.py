import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from threading import Lock

import semantic
import storage
from config import INTERVAL, SHOPS, now

_guard = Lock()
running = set()


def fetch_one(shop, terms):
    try:
        if shop in ("aldi", "denner", "lidl"):
            from sources.discounters import fetch
        else:
            from sources.supermarkets import fetch
        issues = []
        rows = fetch(shop, terms, issues=issues)
        warning = "Teilabruf – " + " ".join(dict.fromkeys(issues)) if issues else None
        count = storage.store_web(shop, rows, warning=warning)
        logging.info("%s: %d Preise eingelesen", shop, count)
        return count
    except Exception as exc:
        logging.warning("Preisabruf %s fehlgeschlagen (%s)", shop, type(exc).__name__)
        storage.failure(shop, f"Abruf fehlgeschlagen ({type(exc).__name__}).")
        return 0
    finally:
        with _guard:
            running.discard(shop)


def due(manual=False):
    interval = timedelta(minutes=5) if manual else timedelta(hours=INTERVAL)
    with storage.db() as c:
        attempts = {r["shop"]: r["attempted"] for r in c.execute("SELECT * FROM runs")}
    return [
        s
        for s in SHOPS
        if s not in running and (s not in attempts or now() - datetime.fromisoformat(attempts[s]) >= interval)
    ]


# Fill unused public search slots independently of the household's receipts.
# Rotate staple categories to build history even with an empty shopping list.
_STAPLES = (
    "Milch",
    "Toilettenpapier",
    "Teigwaren",
    "Reis",
    "Eier",
    "Brot",
    "Mineralwasser",
    "Tomaten",
    "Zucker",
    "Fisch",
    "Joghurt",
    "Gurken",
    "Käse",
    "Äpfel",
    "Butter",
    "Karotten",
    "Alufolie",
    "Kaffee",
    "Tiefkühlgemüse",
    "Salami",
    "Cornichons",
    "Himbeeren",
    "Bier alkoholfrei",
    "Olivenöl",
    "Peperoni",
    "Poulet",
    "Waschmittel",
    "Haferflocken",
    "Rindshackfleisch",
    "Mehl",
    "Lachs",
    "Schinken",
    "Spültabs",
    "Spinat",
    "Apfelsaft",
    "Zwiebeln",
    "Avocado",
    "Rahm",
    "Quark",
    "Kartoffeln",
    "Orangensaft",
    "Bananen",
    "Windeln",
    "Mozzarella",
    "Passata",
    "Schokolade",
    "Ketchup",
    "Pommes",
)


def public_terms(terms, stamp):
    from sources.supermarkets import MAX_TERMS

    names = list(dict.fromkeys(terms))
    if len(names) >= MAX_TERMS:
        return names
    # Choose a stride coprime to the number of staples, including at 24h intervals.
    offset = (stamp.date().toordinal() * 17 + (stamp.hour // 12) * 24) % len(_STAPLES)
    rotation = _STAPLES[offset:] + _STAPLES[:offset]
    return list(dict.fromkeys([*names, *rotation]))[:MAX_TERMS]


def refresh(shops=None, manual=False):
    with _guard:
        shops = due(manual) if shops is None else [s for s in shops if s not in running]
        running.update(shops)
    if not shops:
        return {}
    terms = semantic.expand([r["name"] for r in storage.items() if not r["done"]])
    terms = public_terms(terms, now())
    with ThreadPoolExecutor(max_workers=6) as pool:
        jobs = {pool.submit(fetch_one, s, terms): s for s in shops}
        return {jobs[f]: f.result() for f in as_completed(jobs)}


if __name__ == "__main__":
    import sys

    logging.basicConfig(level=logging.INFO)
    storage.init()
    print(refresh([s for s in sys.argv[1:] if s in SHOPS] or None, True))


# Supplement the last complete crawl for newly added shopping-list terms. A
# search is not a full catalogue run and must not postpone scheduled crawls.
def lookup(terms):
    import hashlib

    from prices import norm
    from sources import supermarkets

    def fingerprint(term):
        return hashlib.sha256(norm(term).encode()).hexdigest()

    terms = semantic.expand(terms)
    with _guard:
        if running.intersection(("coop", "migros")):
            return {"busy": True}
        recent = storage.settings("recent_terms") or {}
        cutoff = (now() - timedelta(hours=2)).isoformat()
        recent = {k: v for k, v in recent.items() if v >= cutoff}
        queries = supermarkets._query_batch([s for s in terms if fingerprint(s) not in recent])
        if not queries:
            return {"cached": True}
        running.update(["coop", "migros"])
    counts = {}
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = {
                pool.submit(supermarkets.fetch, s, queries, only_search=True): s for s in ("coop", "migros")
            }
            for job in as_completed(jobs):
                shop = jobs[job]
                try:
                    raw = job.result()
                    counts[shop] = storage.store_web(shop, raw, partial=True) if raw else 0
                except Exception as err:
                    logging.warning("Zusatzsuche %s: %s", shop, type(err).__name__)
        if len(counts) == 2:
            recent.update({fingerprint(t): now().isoformat() for t in queries})
            storage.save("recent_terms", recent)
        return {"counts": counts}
    finally:
        with _guard:
            running.difference_update(("coop", "migros"))
