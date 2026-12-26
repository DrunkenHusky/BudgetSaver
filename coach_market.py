"""Reprice each confirmed basket, with separate evidence for manual switches."""

from collections import Counter, defaultdict
from datetime import date

import coach_options as variants
import coach_products as products
import prices
import storage
from config import SHOPS


def archive(day):
    """Only evidence observed on the shopping day or explicitly dated and known by then."""
    key = day.isoformat()
    with storage.db() as db:
        entries = db.execute(
            """SELECT * FROM prices WHERE observed=? AND source IN ('web','flyer')
            UNION ALL SELECT * FROM prices WHERE valid_to>=? AND observed<? AND source IN ('web','flyer')""",
            (key, key, key),
        )
        return [dict(row) for row in entries]


def _demands(rows):
    # Two identical packs on one receipt may be covered by one larger pack.
    # Never carry leftover amounts from one shopping trip to another.
    grouped = {}
    for row in rows:
        key = row["batch"], row["shop"], row["name"], row["unit"]
        # Repeats of a pack with no count do not reveal how many rolls or eggs it contains.
        if row["unit"] == "Stk" and row["quantity"] == 1:
            group = variants.group(row["name"])
            family = products.family(row["name"])
            if not ((group and variants.amount(row, group)) or (family and products._amount(row, family))):
                key += (row["id"],)
        if key not in grouped:
            grouped[key] = dict(row, quantity=0, cents=0, count=0)
        item = grouped[key]
        item["quantity"] = round(item["quantity"] + row["quantity"], 6)
        item["cents"] += row["cents"]
        item["count"] += 1
    return list(grouped.values())


def _keys(name):
    yield "title", products._purchase_name(name)
    if family := products.family(name):
        yield "family", family
    if group := variants.group(name):
        yield "variant", group


def _index(catalogue, day, context):
    latest = {}
    for p in catalogue:
        if p["source"] not in ("web", "flyer") or p["shop"] not in SHOPS or p["observed"] > day.isoformat():
            continue
        key = (p["shop"], p.get("url") or p["id"])
        previous = latest.get(key)
        if not previous or (p["observed"], p["id"]) > (previous["observed"], previous["id"]):
            latest[key] = p
    index = defaultdict(list)
    for p in latest.values():
        if prices.status(p, day) != "current" or context.blocked(p["name"]):
            continue
        for key in _keys(p["name"]):
            index[key].append(p)
    return index


def _quote(row, p, context):
    base, scale = prices.UNITS[row["unit"]]
    other, factor = prices.UNITS[p["unit"]]
    if base != other:
        return
    name, title = row["name"], p["name"]
    family = products.family(name)
    same = products._purchase_name(name) == products._purchase_name(title)
    group = variants.group(name)
    if group and not variants.amount(row, group):
        return
    if base == "Stk" and not group:
        # One unspecified package is not evidence of portion count/weight.
        if not family or not products._amount(row, family) or not products._amount(p, family):
            return
    if family and not products._amount(row, family) and not group:
        return
    frozen = bool(products._FROZEN.search(prices.norm(p.get("delivery_note") or "")))
    if frozen and not products._FROZEN.search(prices.norm(name)):
        return
    caution = None
    if not same and not products.comparable(name, title):
        caution = variants.review(row, p, context)
        if not caution:
            return
    if group and (same or caution):
        size = variants.amount(p, group)
        if not size or (group == "beer" and (size != 500 or variants.amount(row, group) % 500)):
            return
    q = prices.price_for(row, p)
    if not q or (p.get("max_packs") is not None and q["packs"] > p["max_packs"]):
        return
    required = round(row["quantity"] * scale, 6)
    supplied = round(q["packs"] * p["quantity"] * factor, 6)
    ratio = supplied / required
    if not 1 <= ratio <= (2 if caution else 1.5):
        return
    return dict(
        shop=p["shop"],
        name=title,
        quantity=p["quantity"],
        unit=p["unit"],
        cents=p["cents"],
        observed=p["observed"],
        source=p["source"],
        url=p.get("url"),
        promo=bool(p["promo"]),
        total=q["total"],
        packs=q["packs"],
        per=q["per"],
        base=base,
        caution=caution,
        extra=round((supplied - required) / scale, 6),
        brand=variants.private_label(p["shop"], title),
        saving=row["cents"] - q["total"],
    )


def _rank(q):
    return q["total"], bool(q["caution"]), q["extra"], q["name"], q["shop"]


def _position(row, index, context):
    strict, flexible, private = {}, {}, None
    item = {
        k: row[k]
        for k in ("id", "batch", "shop", "name", "category", "quantity", "unit", "cents", "observed", "count")
    }
    item["brand"] = variants.private_label(row["shop"], row["name"])
    blocked = context.blocked(row["name"])
    candidates = {} if blocked else {p["id"]: p for k in _keys(row["name"]) for p in index.get(k, ())}
    base, scale = prices.UNITS[row["unit"]]
    per = row["cents"] * (1 if base == "Stk" else 1000) / (row["quantity"] * scale)
    best_unit = True
    for product in candidates.values():
        q = _quote(row, product, context)
        if not q:
            continue
        shop = q["shop"]
        if not q["caution"]:
            # Compare exact unit prices too, so a larger pack cannot imply a bargain.
            _, factor = prices.UNITS[product["unit"]]
            best_unit &= (
                row["cents"] * product["quantity"] * factor
                <= product["cents"] * row["quantity"] * scale + 1e-7
            )
            if shop not in strict or _rank(q) < _rank(strict[shop]):
                strict[shop] = q
        elif shop not in flexible or _rank(q) < _rank(flexible[shop]):
            flexible[shop] = q
        if (
            q["saving"] > 0
            and q["brand"]
            and q["brand"] != item["brand"]
            and (not private or _rank(q) < _rank(private))
        ):
            private = q
    flexible = {s: q for s, q in flexible.items() if s not in strict or q["total"] < strict[s]["total"]}
    good = bool(
        len(strict) >= 2
        and best_unit
        and min(q["total"] for q in (*strict.values(), *flexible.values())) >= row["cents"]
    )
    reason = None
    if not strict:
        if blocked:
            reason = "Im Haushalt ausgeschlossen"
        elif flexible:
            reason = "Nur abweichende Varianten"
        elif base == "Stk" and not (
            products.family(row["name"]) and products._amount(row, products.family(row["name"]))
        ):
            reason = "Packungsgrösse unklar"
        elif candidates:
            reason = "Menge oder Merkmale nicht vergleichbar"
        else:
            reason = "Kein passendes Angebot erfasst"
    return dict(
        **item,
        quotes=strict,
        variants=flexible,
        private=private,
        good=good,
        reason=reason,
        per=round(per),
        base=base,
    )


def summarize(items, flexible=False, *, incomplete=0):
    quotes = [{**i["quotes"], **(i["variants"] if flexible else {})} for i in items]
    total = sum(i["count"] for i in items)
    common = [(i, q) for i, q in zip(items, quotes, strict=True) if len(q) == len(SHOPS)]
    shops = []
    for shop in SHOPS:
        present = [(i, q[shop]) for i, q in zip(items, quotes, strict=True) if shop in q]
        count = sum(i["count"] for i, _ in present)
        paid = sum(i["cents"] for i, _ in present)
        subtotal = sum(o["total"] for _, o in present)
        shops.append(
            dict(
                shop=shop,
                matched=count,
                missing=total - count,
                paid=paid if count else None,
                subtotal=subtotal if count else None,
                total=subtotal if count and count == total and not incomplete else None,
                common=sum(q[shop]["total"] for _, q in common) if common else None,
                variants=sum(i["count"] for i, o in present if o["caution"]),
            )
        )
    complete = [s for s in shops if s["total"] is not None]
    # A partial shop may still be cheapest. Only rank fully comparable baskets.
    winners = []
    if len(complete) >= 2:
        minimum = min(s["total"] for s in complete)
        winners = [s["shop"] for s in complete if s["total"] == minimum]
    return dict(
        shops=shops,
        winners=winners,
        complete=len(complete),
        common=sum(i["count"] for i, _ in common),
        common_paid=sum(i["cents"] for i, _ in common),
        covered=sum(i["count"] for i, q in zip(items, quotes, strict=True) if q),
    )


def compare(rows, catalogue, day, context):
    index = _index(catalogue, day, context) if rows else {}
    items = [_position(row, index, context) for row in _demands(rows)]
    totals = Counter()
    printed = {}
    for row in rows:
        totals[row["batch"]] += row["cents"]
        if row.get("printed") is not None:
            printed[row["batch"]] = row["printed"]
    incomplete = sum(totals[batch] != amount for batch, amount in printed.items())
    discounts = sum(
        (row["regular"] - row["cents"])
        for row in rows
        if row["promo"] and (row.get("regular") or 0) > row["cents"]
    )
    opportunities = Counter()
    switches = Counter()
    for item in items:
        price = min((q["total"] for q in item["quotes"].values()), default=item["cents"])
        opportunities[item["category"]] += max(0, item["cents"] - price)
        # One offer per need, including repeat lines. Replacing only the
        # cheaper lines is a scenario, not the total of a newly priced cart.
        if option := item["variants"].get(item["shop"]):
            if option["saving"] > 0:
                switches[item["category"]] += option["saving"]
    return dict(
        day=day.isoformat(),
        positions=len(rows),
        paid=sum(r["cents"] for r in rows),
        incomplete=incomplete,
        strict=summarize(items, incomplete=incomplete),
        flexible=summarize(items, True, incomplete=incomplete),
        items=items,
        private_count=sum(bool(i["private"]) for i in items),
        good=sum(i["count"] for i in items if i["good"]),
        discounts=discounts,
        promo_lines=sum(bool(row["promo"]) for row in rows),
        opportunities=dict(opportunities),
        switches=dict(switches),
    )


def historical(rows, context):
    if not rows or len({row["batch"] for row in rows}) != 1:
        raise ValueError("Bitte für den damaligen Preisvergleich einen einzelnen Bon wählen.")
    day = date.fromisoformat(rows[0]["observed"])
    return compare(rows, archive(day), day, context)
