"""Evidence from this household's receipts and observed same-store promotions.

No network calls. The exact retailer, title and measurement dimension identify a
product. Purchase frequency is expressed in days, never as estimated consumption.
"""

import re
from collections import defaultdict
from datetime import date, timedelta
from functools import lru_cache
from itertools import pairwise
from statistics import median

import coach_products
import prices
import storage

_DRY = {
    "Haferflocken",
    "Spaghetti",
    "Penne",
    "Fusilli",
    "Reis",
    "Basmatireis",
    "Jasminreis",
    "Sushireis",
    "Risottoreis",
    "Paellareis",
    "Mehl",
    "Dinkelmehl",
    "Zopfmehl",
    "Linsen",
    "Zucker",
}
_PERISHABLE = re.compile(
    r"frisch|kue?hl|frozen|tief|gefror|gekocht|gegart|garfertig|offen|gekeimt|"
    r"sous vide|ready|express|fertig|salat|sauce|frischei|vorgegart|konserve|pasteurisiert"
)


_PAPER = re.compile(r"\b(?:toilettenpapier|haushalts?papier|kuchenpapier|kuchenrollen?)\b")
_TABS = re.compile(r"\b(?:geschirrspul(?:er)?(?: [a-z0-9]+)*|spul) ?tabs\b")
_FROZEN = re.compile(r"\b(?:t ?k\b|tief(?:ge)?kue?hl|tiefgefror|frozen|surgele)")
_PACK = re.compile(r"\b(\d+) ?(?:rollen|tabs|stuck|stk)\b")


@lru_cache(maxsize=2048)
def _family(name):
    title = prices.norm(name)
    if _PAPER.search(title) and "feucht" not in title:
        return "Toilettenpapier" if "toilettenpapier" in title else "Küchenpapier"
    if _TABS.search(title):
        return "Geschirrspültabs"
    return coach_products.family(name)


def _measurable(r):
    family = _family(r["name"])
    if r["unit"] != "Stk":
        if family in {"Toilettenpapier", "Küchenpapier", "Geschirrspültabs", "Eier"}:
            return False
        if prices.UNITS[r["unit"]][0] == "l" and (
            family in _DRY or coach_products.category(r["name"]) in {"produce", "meat"}
        ):
            return False
        return True
    count = r["quantity"]
    if count <= 1 or not float(count).is_integer():
        return False
    name = prices.norm(r["name"])
    if family in {"Toilettenpapier", "Küchenpapier"}:
        if "feucht" in name or not re.search(r"\b[1-6] ?(?:lagen|lagig\w*)\b", name):
            return False
    elif family != "Geschirrspültabs":
        return False
    # A product feature such as "All-in-1 Tabs" is not a count.
    stated = _PACK.search(re.sub(r"\ball in 1\b", "", name))
    if not stated:
        return True
    n = int(stated[1])
    return n > 1 and (count % n == 0 if r["source"] == "receipt" else count == n)


def _hint(name):
    title = prices.norm(name)
    family = _family(name)
    if _FROZEN.search(title):
        return "Tiefkühlware. Vor dem Kauf Platz im Tiefkühler prüfen und die Kühlkette einhalten."
    if coach_products.category(name) == "meat":
        return "Nur eine rechtzeitig benötigte Menge kaufen. Kühlhinweise und Verbrauchsdatum beachten."
    if family in {"Toilettenpapier", "Küchenpapier"}:
        return "Trocken lagern. Vor dem Kauf auch Blattzahl pro Rolle und Lagen vergleichen."
    if family == "Geschirrspültabs":
        return "Im Originalbehälter trocken und für Kinder unzugänglich lagern."
    if family in _DRY and not _PERISHABLE.search(title):
        return "Trockenware. Bestand, Haltbarkeit und Platz prüfen. Ältere Packungen zuerst verwenden."
    return None


def _key(row):
    return row["shop"], row["name"], prices.UNITS[row["unit"]][0]


def _size(row):
    """Use grams or millilitres until display time."""
    return row["quantity"] * prices.UNITS[row["unit"]][1]


def _per(row):
    return row["cents"] * (1 if row["unit"] == "Stk" else 1000) / _size(row)


def _receipt_groups(history):
    """Exclude questionable product-months from inferences, never change the ledger."""
    batches = defaultdict(list)
    for row in history:
        batches[row["batch"]].append(row)
    fingerprints = set()
    uncertain = set()
    groups = defaultdict(lambda: defaultdict(list))
    for items in batches.values():
        first = items[0]
        month = first["observed"][:7]
        lines = tuple(sorted((r["name"], r["unit"], r["quantity"], r["cents"]) for r in items))
        signature = first["shop"], first["observed"], lines
        printed = first.get("printed")
        duplicate = signature in fingerprints
        fingerprints.add(signature)
        incomplete = printed is not None and printed != sum(r["cents"] for r in items)
        for r in items:
            key = _key(r)
            if incomplete or duplicate or r.get("condition"):
                uncertain.add((key, month))
            groups[key][month].append(r)
    for key, month in uncertain:
        groups[key].pop(month, None)
    return groups


def _habit(row, month, current, past):
    if not current or len(past) < 3:
        return None
    shop, name, base = _key(row)

    def count_days(items):
        return len({r["observed"] for r in items})

    def spent(items):
        return sum(r["cents"] for r in items)

    def rate(items):
        return spent(items) * (1 if base == "Stk" else 1000) / sum(_size(r) for r in items)

    days = count_days(current)
    usual = median(count_days(items) for items in past)
    frequent = days >= usual + 2 and days >= 1.5 * usual
    per = typical_per = None
    expensive = False
    if all(_measurable(r) for items in [current, *past] for r in items):
        raw = rate(current)
        baseline = median(rate(items) for items in past)
        per, typical_per = round(raw), round(baseline)
        # A fraction of a centime per tablet can otherwise trigger a false alert.
        expensive = typical_per > 0 and raw * 100 >= baseline * 115 and per * 100 >= typical_per * 115
    if not frequent and not expensive:
        return None
    return dict(
        name=name,
        shop=shop,
        category=row["category"],
        month=month,
        months=len(past),
        days=days,
        typical_days=usual,
        spent=spent(current),
        typical_spent=round(median(spent(items) for items in past)),
        frequent=frequent,
        expensive=expensive,
        base=base if per is not None else None,
        per=per,
        typical_per=typical_per,
    )


def _snapshots(keys, day):
    """One indexed lookup per chunk of receipt titles, including superseded web prices."""
    result = defaultdict(list)
    names = sorted({name for _, name, _ in keys})
    if not names:
        return result
    start, end = (day - timedelta(days=179)).isoformat(), day.isoformat()
    with storage.db() as db:
        for i in range(0, len(names), 200):
            group = names[i : i + 200]
            placeholders = ",".join("?" for _ in group)
            rows = db.execute(
                f"""SELECT shop,name,unit,quantity,cents,observed,valid_from,valid_to,promo,source
                    FROM prices INDEXED BY product_names
                    WHERE name IN ({placeholders}) AND observed BETWEEN ? AND ?
                    AND source IN ('web','flyer') AND (condition IS NULL OR condition='')""",
                [*group, start, end],
            )
            for r in rows:
                key = _key(r)
                if key not in keys or not _measurable(r):
                    continue
                # A flyer can be entered before it takes effect. Count it once,
                # and only once the sale actually starts.
                observed = max(r["observed"], r["valid_from"] or r["observed"])
                until = r["valid_to"] or observed
                if observed > end or until < observed:
                    continue
                result[key].append((observed, min(until, end), bool(r["promo"]), _per(r)))
    return result


def _campaigns(samples):
    """Coalesce repeated scrapes and require a regular-price day between sales."""
    normal = {}
    sales = {}
    for start, end, promo, rate in samples:
        if promo:
            last, best = sales.get(start, (end, rate))
            sales[start] = max(last, end), min(best, rate)
        else:
            normal[start] = min(normal.get(start, rate), rate)
    # A cheaper ordinary pack on the same date defeats the claimed promotion.
    for stamp in normal.keys() & sales.keys():
        if normal[stamp] <= sales[stamp][1]:
            del sales[stamp]
    if len(sales) < 2 or len(normal) < 3:
        return None

    # A non-promoted pack observed alongside a promotion cannot establish a break.
    episodes = []
    regular = []
    until = ""
    for stamp in sorted(normal.keys() | sales.keys()):
        if stamp not in sales:
            if stamp > until:
                regular.append((stamp, normal[stamp]))
            continue
        end, rate = sales[stamp]
        when = date.fromisoformat(stamp)
        if not episodes or (regular and regular[-1][0] > until and (when - episodes[-1][0]).days >= 7):
            episodes.append((when, []))
        episodes[-1][1].append((stamp, rate))
        until = max(until, end)

    if len(regular) < 3 or len(episodes) < 2:
        return None
    baseline = median(rate for _, rate in regular)
    # Each sale has one vote even if the crawler ran daily for several weeks.
    proven = []
    for start, entries in episodes:
        rate = median(price for _, price in entries)
        if 0 < rate <= baseline * 0.9:
            proven.append((start, rate, entries[-1][0]))
    if len(proven) < 2:
        return None
    target = round(median(p[1] for p in proven))
    if not 0 < target < round(baseline):
        return None
    gaps = [(b[0] - a[0]).days for a, b in pairwise(proven)]
    return dict(
        days=len(regular) + len(sales),
        episodes=len(proven),
        last=proven[-1][2],
        regular=round(baseline),
        target=target,
        interval_days=round(median(gaps)) if len(gaps) >= 2 else None,
    )


def _current(catalogue, keys, day):
    """Use the latest revision of a web listing, including changes to its conditions."""
    latest = {}
    for r in catalogue:
        if r["source"] not in {"web", "flyer"} or r["observed"] > day.isoformat():
            continue
        identity = (r["shop"], r.get("url")) if r.get("url") else ("flyer", r["id"])
        old = latest.get(identity)
        if not old or (r["observed"], r["id"]) > (old["observed"], old["id"]):
            latest[identity] = r

    best = {}
    for r in latest.values():
        key = _key(r)
        if key not in keys or prices.status(r, day) != "current" or not _measurable(r):
            continue
        if r.get("max_packs") is not None and r["max_packs"] < 1:
            continue
        if key not in best or (_per(r), r["cents"]) < (_per(best[key]), best[key]["cents"]):
            best[key] = r
    return best


def _stock(offer, past, recent):
    """Only suggest a cap, assuming an empty cupboard, no order and no shelf-life estimate."""
    family = _family(offer["name"])
    base = _key(offer)[2]
    title = prices.norm(offer["name"])
    if _FROZEN.search(title):
        return None
    if base == "Stk":
        if not all(_measurable(r) for items in past for r in items):
            return None
    elif base != "kg" or family not in _DRY or _PERISHABLE.search(title):
        return None
    # The lowest of three measured monthly purchases is an upper bound.
    # Already purchased amounts of the same food at any retailer count against it.
    limit = min(sum(_size(r) for r in items) for items in past)
    for r in recent:
        if _family(r["name"]) == family:
            if _key(r)[2] != base or not _measurable(r):
                return None
            limit -= _size(r)
    size = _size(offer)
    packs = min(2, int(round(limit / size, 8)))
    if offer.get("max_packs") is not None:
        packs = min(packs, offer["max_packs"])
    if packs < 1:
        return None
    scale = 1 if base == "Stk" else 1000
    return dict(
        base=base,
        quantity=round(packs * size / scale, 6),
        packs=packs,
        pack=round(size / scale, 6),
        price=packs * offer["cents"],
        months=len(past),
    )


def analyse(rows, history, catalogue, day, context):
    """Return up to five signals per section. Price amounts are in centimes."""
    output = dict(months=0, habits=[], deals=[])
    if not rows:
        return output
    month = max(r["observed"] for r in rows)[:7]
    first = date.fromisoformat(month + "-01")
    previous = []
    for _ in range(5):
        first = (first - timedelta(days=1)).replace(day=1)
        previous.append(first.isoformat()[:7])
    first_day, last_day = first.isoformat(), day.isoformat()
    history = [r for r in history if first_day <= r["observed"] <= last_day and r["observed"][:7] <= month]
    output["months"] = len({r["observed"][:7] for r in history} - {month})
    groups = _receipt_groups(history)
    selected = {}
    for r in rows:
        key = _key(r)
        if month not in groups[key] or context.blocked(r["name"]):
            continue
        if key not in selected or (r["observed"], r["id"]) > (selected[key]["observed"], selected[key]["id"]):
            selected[key] = r
    samples = _snapshots({k for k, row in selected.items() if _measurable(row)}, day)
    campaigns = {key: deal for key, observations in samples.items() if (deal := _campaigns(observations))}
    offers = _current(catalogue, campaigns, day) if campaigns else {}
    cutoff = (day - timedelta(days=29)).isoformat()
    recent = [r for r in history if r["observed"] >= cutoff]
    for key, row in selected.items():
        months = groups[key]
        past = [months[m] for m in previous if m in months]
        habit = _habit(row, month, months[month], past)
        if habit:
            output["habits"].append(habit)
        campaign = campaigns.get(key)
        if not campaign:
            continue
        offer = offers.get(key)
        current = round(_per(offer)) if offer else None
        active = bool(offer and offer["promo"] and _per(offer) <= campaign["target"])
        stock = None
        if active and day.isoformat()[:7] == month and all(m in months for m in previous[:3]):
            stock = _stock(offer, [months[m] for m in previous[:3]], recent)
        output["deals"].append(
            dict(
                name=row["name"],
                shop=row["shop"],
                category=row["category"],
                base=key[2],
                paid=round(_per(row)),
                current=current,
                active=active,
                stock=stock,
                storage_hint=_hint(row["name"]),
                **campaign,
            )
        )

    output["habits"].sort(key=lambda r: (r["spent"] - r["typical_spent"], r["spent"]), reverse=True)
    output["deals"].sort(key=lambda r: (r["active"], r["episodes"], r["last"]), reverse=True)
    for k in ("habits", "deals"):
        output[k] = output[k][:5]
    return output
