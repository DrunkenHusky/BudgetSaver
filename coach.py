"""Receipt-based household spending, dated price evidence and prospective savings."""

from calendar import monthrange
from collections import Counter, defaultdict
from datetime import date, timedelta
from statistics import median

from pydantic import BaseModel, ConfigDict, Field, field_validator

import coach_products as products
import household
import matching
import prices
import savings
import storage
import swiss_season
from config import today


class Goals(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    total: int = Field(0, ge=0, le=10000000)
    categories: dict[str, int] = Field(default_factory=dict)

    @field_validator("categories")
    @classmethod
    def validate_goals(cls, v):
        if any(k not in products.CATEGORIES or not 0 <= x <= 10000000 for k, x in v.items()):
            raise ValueError("Ungültiges Monatsziel.")
        return {k: x for k, x in v.items() if x}


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    line_id: int = Field(gt=0)
    offer_id: int = Field(gt=0)
    total: int = Field(gt=0)


def accept(body):
    with storage.db() as db:
        row = db.execute(
            """SELECT p.* FROM prices p JOIN imports i ON p.batch=i.id
             WHERE p.id=? AND p.source='receipt' AND i.kind='receipt' AND i.observed<=?""",
            (body.line_id, today().isoformat()),
        ).fetchone()
    if not row:
        raise ValueError("Dieser Bon ist nicht mehr verfügbar.")
    receipt = dict(row)
    option = products.candidate(receipt, storage.records(), household.Context())
    if not option or (option["id"], option["total"]) != (body.offer_id, body.total):
        raise ValueError("Der Vorschlag hat sich geändert. Bitte erneut vergleichen.")
    savings.save(receipt, option)


def _totals(rows, goal, elapsed, length, previous):
    total = sum(r["cents"] for r in rows)
    target = round(goal * elapsed / length) if goal else None
    return dict(
        spent=total,
        goal=goal,
        pace=target,
        difference=total - target if target is not None and rows else None,
        previous=sum(r["cents"] for r in previous) if previous else None,
    )


def _categorize(rows):
    result = defaultdict(list)
    for r in rows:
        result[products.category(r["name"])].append(r)
    return result


def _months():
    with storage.db() as db:
        return [
            r[0]
            for r in db.execute(
                """SELECT DISTINCT substr(observed,1,7) AS month FROM imports
                    WHERE kind='receipt' AND observed<=? ORDER BY month DESC""",
                (today().isoformat(),),
            )
        ]


def _receipt_lines(start, end):
    with storage.db() as db:
        return [
            dict(r)
            for r in db.execute(
                """SELECT p.* FROM prices p JOIN imports i ON p.batch=i.id
          WHERE i.kind='receipt' AND p.source='receipt' AND p.observed=i.observed AND i.observed BETWEEN ? AND ?
          ORDER BY p.observed DESC,p.id DESC""",
                (start.isoformat(), end.isoformat()),
            )
        ]


def _history(rows, start, end):
    """Compare unit costs only for the exact same name in the same store on prior dates."""
    days = defaultdict(dict)
    tracked = {(r["name"], r["shop"]) for r in rows}
    if not rows:
        return days
    with storage.db() as db:
        # Limit the indexed reads to titles on the selected receipts.
        for name, shop in tracked:
            entries = db.execute(
                """SELECT * FROM prices WHERE name=? AND shop=? AND observed>=?
                AND observed<? AND (condition IS NULL OR condition='')""",
                (name, shop, (start - timedelta(days=90)).isoformat(), end.isoformat()),
            )
            for r in entries:
                base, size = prices.UNITS[r["unit"]]
                if (
                    base == "Stk"
                    or (r["valid_from"] and r["valid_from"] > r["observed"])
                    or (r["valid_to"] and r["valid_to"] < r["observed"])
                ):
                    continue
                group = days[(name, shop, base)]
                unit_cost = r["cents"] * 1000 / (size * r["quantity"])
                day = r["observed"]
                group[day] = min(group.get(day, unit_cost), unit_cost)
    return days


def _prior(r, history):
    base, size = prices.UNITS[r["unit"]]
    oldest = (date.fromisoformat(r["observed"]) - timedelta(days=90)).isoformat()
    values = [
        p for k, p in history.get((r["name"], r["shop"], base), {}).items() if oldest <= k < r["observed"]
    ]
    if len(values) < 3:
        return
    typical = median(values)
    actual = r["cents"] * 1000 / (r["quantity"] * size)
    if typical > 0 and actual >= typical * 1.15:
        return dict(
            base=base,
            typical=round(typical),
            actual=round(actual),
            days=len(values),
            percent=round(100 * (actual / typical - 1)),
        )


def _season(name, month, context, note=""):
    season = swiss_season.check(name, month, note)
    if not season or season["status"] != "out":
        return None
    season["alternatives"] = [n for n in season["alternatives"] if not context.blocked(n)]
    return season


def _seasonal_price(row, season, catalogue, context):
    """A different fruit is a suggestion only. Use real, current prices for equal weight."""
    base, scale = prices.UNITS[row["unit"]]
    if base != "kg":
        return None
    options = {x.split(" (")[0] for x in season["alternatives"]}
    found = []
    for o in catalogue:
        if o["shop"] != row["shop"] or context.blocked(o["name"]) or prices.UNITS[o["unit"]][0] != "kg":
            continue
        if o["source"] == "receipt" or prices.status(o, today()) != "current":
            continue
        kind = swiss_season.check(o["name"], today().month, o.get("delivery_note") or "")
        if not kind or kind["label"] not in options or kind["status"] == "out":
            continue
        p = prices.price_for(row, o)
        if not p or p["total"] >= row["cents"]:
            continue
        amount = p["packs"] * p["quantity"] * prices.UNITS[p["unit"]][1]
        if amount <= row["quantity"] * scale * 1.5:
            found.append(dict(p, difference=row["cents"] - p["total"]))
    return min(found, key=lambda o: o["total"], default=None)


def _tips(rows, catalogue, context, start, end):
    if not rows:
        return []
    index = defaultdict(list)
    for o in catalogue:
        if o["source"] != "receipt" and prices.status(o, today()) == "current":
            group = products.family(o["name"])
            if group:
                index[o["shop"], group].append(o)
    history = _history(rows, start, end)
    seen = set()
    tips = []
    for r in rows:
        key = r["shop"], r["name"], r["unit"], r["quantity"]
        if key in seen:
            continue
        seen.add(key)
        family = products.family(r["name"])
        alt = products.candidate(r, index[r["shop"], family], context) if family else None
        seasonal = _season(r["name"], start.month, context)
        if seasonal:
            seasonal["comparison"] = _seasonal_price(r, seasonal, catalogue, context)
        prior = _prior(r, history)
        if not alt and not prior and not seasonal:
            continue
        info = {k: r[k] for k in ("id", "name", "unit", "quantity", "cents", "shop", "observed", "batch")}
        info["category"] = products.category(r["name"])
        if alt:
            base, factor = prices.UNITS[r["unit"]]
            requested = r["quantity"] * factor
            included = alt["quantity"] * prices.UNITS[alt["unit"]][1] * alt["packs"]
            info.update(
                unit_cost=round(r["cents"] * (1 if base == "Stk" else 1000) / requested),
                extra=round((included - requested) / factor, 4),
            )
        tips.append(
            dict(
                receipt=info,
                alternative=alt,
                history=prior,
                season=seasonal,
            )
        )
    tips.sort(key=lambda t: -(t["alternative"] or {}).get("saving", 0))
    return tips


def _next(catalogue, context):
    prefs = storage.settings()
    items = [r for r in storage.items() if not r["done"]]
    matcher = matching.Matcher([r["name"] for r in items], context=context)
    shopping = prices.plan(
        items, catalogue, prefs["limit"], prefs["fee"], prefs["enabled"], matcher=matcher
    )
    latest = {}
    day = today()
    for r in _receipt_lines(day - timedelta(days=6), day):
        family = products.family(r["name"])
        if family:
            latest.setdefault(family, r["observed"])
    advice = []
    for line in shopping["rows"]:
        o = line["best"]
        title = o["name"] if o else line["name"]
        season = _season(title, day.month, context, (o or {}).get("delivery_note") or "")
        last = latest.get(products.family(title))
        excess = None
        if o:
            base, size = prices.UNITS[line["unit"]]
            pack, mult = prices.UNITS[o["unit"]]
            if base == pack:
                supplied = o["quantity"] * mult * o["packs"] / size
                if supplied >= line["quantity"] * 1.2:
                    excess = round(supplied - line["quantity"], 4)
        out = season if season and season["status"] == "out" else None
        rule = o["name"] if o and o.get("match") == "Sparregel" else None
        if any((last, excess, out, rule)):
            advice.append(
                dict(
                    name=line["name"],
                    unit=line["unit"],
                    quantity=line["quantity"],
                    recent=last,
                    extra=excess,
                    season=out,
                    rule=rule,
                )
            )
    return dict(list=prefs["active"], advice=advice)


def report(month=None):
    day = today()
    current = day.strftime("%Y-%m")
    available = _months()
    selected = month or next(iter(available), current)
    try:
        start = date.fromisoformat(selected + "-01")
    except (ValueError, TypeError):
        raise ValueError("Monat als JJJJ-MM wählen.") from None
    if start > day or start.year < 1900 or selected != start.strftime("%Y-%m"):
        raise ValueError("Bitte einen gültigen bisherigen Monat wählen.")
    length = monthrange(start.year, start.month)[1]
    end = min(day, start.replace(day=length))
    before = start - timedelta(days=1)
    prev_end = before if end.day == length else before.replace(day=min(before.day, end.day))
    rows = _receipt_lines(start, end)
    prev = _receipt_lines(before.replace(day=1), prev_end)
    groups, prior = _categorize(rows), _categorize(prev)
    goals = Goals.model_validate(storage.settings("coach_goals", {}))
    stats = _totals(rows, goals.total, end.day, length, prev)
    categories = []
    for k, label in products.CATEGORIES.items():
        money = _totals(groups[k], goals.categories.get(k, 0), end.day, length, prior[k])
        if not groups[k] and rows and money["goal"]:
            money["difference"] = -money["pace"]
        categories.append(dict(id=k, label=label, **money))
    categories.sort(key=lambda r: -r["spent"])
    context = household.Context()
    catalogue = storage.records()
    tips = _tips(rows, catalogue, context, start, end)
    # Do not silently collapse real, repeated purchases. Warn on identical imports only.
    baskets = defaultdict(list)
    for r in rows:
        baskets[(r["shop"], r["observed"], r["batch"])].append(
            (r["name"], r["quantity"], r["unit"], r["cents"])
        )
    counts = Counter((shop, day, tuple(sorted(lines))) for (shop, day, _), lines in baskets.items())
    duplicates = [dict(shop=s, day=d, count=n) for (s, d, _), n in counts.items() if n > 1]
    stores = Counter()
    for r in rows:
        stores[r["shop"]] += r["cents"]
    return dict(
        month=selected,
        months=list(dict.fromkeys([current, *available, selected])),
        as_of=day.isoformat(),
        end=end.isoformat(),
        previous_end=prev_end.isoformat(),
        duplicates=duplicates,
        receipts=len({r["batch"] for r in rows}),
        lines=len(rows),
        stats=stats,
        weekly=round(goals.total / 4.3) if goals.total else None,
        categories=categories,
        stores=dict(stores.most_common()),
        tips=tips,
        next=_next(catalogue, context),
        rules=savings.rules(),
        amounts="Rappen",
        currency="CHF",
    )
