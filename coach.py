"""Receipt-based household spending, dated price evidence and prospective savings."""

from calendar import monthrange
from collections import Counter, defaultdict
from datetime import date, timedelta
from statistics import median

from pydantic import BaseModel, ConfigDict, Field, field_validator

import coach_ai
import coach_market
import coach_options
import coach_products as products
import coach_trends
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


class CategoryChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    line_id: int = Field(gt=0)
    category: str = Field(max_length=32)

    @field_validator("category")
    @classmethod
    def known_category(cls, value):
        if value and value not in products.CATEGORIES:
            raise ValueError("Unbekannte Kategorie.")
        return value


def change_category(change: CategoryChange):
    """An explicit household preference follows the exact label at this retailer only."""
    with storage.db() as db:
        item = db.execute(
            """SELECT p.shop,p.name FROM prices p JOIN imports i ON i.id=p.batch
            WHERE p.id=? AND p.source='receipt' AND i.kind='receipt' AND p.observed=i.observed""",
            (change.line_id,),
        ).fetchone()
        if item is None:
            raise ValueError("Diese Bonzeile ist nicht mehr verfügbar.")
        if change.category:
            db.execute(
                "INSERT OR REPLACE INTO coach_categories(shop,name,category) VALUES(?,?,?)",
                (*item, change.category),
            )
        else:
            db.execute("DELETE FROM coach_categories WHERE shop=? AND name=?", tuple(item))


def _categorize(rows):
    result = defaultdict(list)
    for r in rows:
        result[r["category"]].append(r)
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
        rows = [
            dict(r)
            for r in db.execute(
                """SELECT p.id,p.shop,p.name,p.cents,p.observed,p.unit,p.quantity,p.batch,
                          p.source,p.condition,p.promo,p.regular,t.cents AS printed,c.category AS manual
                  FROM prices p JOIN imports i ON p.batch=i.id
                  LEFT JOIN receipt_totals t ON t.batch=p.batch
                  LEFT JOIN coach_categories c ON c.shop=p.shop AND c.name=p.name
                 WHERE i.kind='receipt' AND p.source='receipt' AND p.observed=i.observed
                   AND p.observed BETWEEN ? AND ?
                 ORDER BY p.observed DESC,p.id DESC""",
                (start.isoformat(), end.isoformat()),
            )
        ]
    for row in rows:
        row["category"] = row["manual"] or products.category(row["name"])
        row["manual"] = bool(row["manual"])
    return rows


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
    manual_index = defaultdict(list)
    for o in catalogue:
        if o["source"] == "web" and (group := coach_options.group(o["name"])):
            manual_index[o["shop"], group].append(o)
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
        manual = None
        if not alt and (group := coach_options.group(r["name"])):
            manual = coach_options.candidate(r, manual_index[r["shop"], group], context)
        if not alt and not prior and not seasonal and not manual:
            continue
        info = {k: r[k] for k in ("id", "name", "unit", "quantity", "cents", "shop", "observed", "batch")}
        info["category"] = r["category"]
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
                option=manual,
                history=prior,
                season=seasonal,
            )
        )
    tips.sort(key=lambda t: -(t["alternative"] or t["option"] or {}).get("saving", 0))
    return tips


def _next(catalogue, context):
    prefs = storage.settings()
    items = [r for r in storage.items() if not r["done"]]
    matcher = matching.Matcher([r["name"] for r in items], context=context)
    shopping = prices.plan(items, catalogue, prefs["limit"], prefs["fee"], prefs["enabled"], matcher=matcher)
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


def _period(selected, day):
    try:
        start = date.fromisoformat(selected + "-01")
    except (ValueError, TypeError):
        raise ValueError("Monat als JJJJ-MM wählen.") from None
    if start > day or start.year < 1900 or selected != start.strftime("%Y-%m"):
        raise ValueError("Bitte einen gültigen bisherigen Monat wählen.")
    length = monthrange(start.year, start.month)[1]
    end = min(day, start.replace(day=length))
    return start, end, length


def lines(month, category, batch=None):
    if category not in products.CATEGORIES:
        raise ValueError("Unbekannte Kategorie.")
    start, end, _ = _period(month, today())
    fields = ("id", "name", "observed", "shop", "unit", "quantity", "cents", "manual")
    return [
        {k: row[k] for k in fields}
        for row in _receipt_lines(start, end)
        if row["category"] == category and (batch is None or row["batch"] == batch)
    ]


def _repeat_choices(rows):
    """Show one fewer repeated item as an optional scenario, never as a cheaper offer."""
    counts = Counter()
    examples = {}
    for row in rows:
        # Only compare identical, individually priced lines on a single receipt.
        # A duplicate upload is not evidence of a second pack in that basket.
        if row["condition"] or row["promo"]:
            continue
        key = (row["batch"], row["name"], row["unit"], row["quantity"], row["cents"])
        counts[key] += 1
        examples[key] = row
    choices = {}
    for key, count in counts.items():
        if count < 2:
            continue
        item = examples[key]
        product = item["shop"], item["name"], item["unit"], item["quantity"]
        if product not in choices:
            entry = {
                k: item[k]
                for k in ("name", "category", "shop", "observed", "batch", "unit", "quantity", "cents")
            }
            choices[product] = dict(entry, count=count)
    return sorted(choices.values(), key=lambda x: -x["cents"])[:12]


def _summaries(rows):
    receipts = {}
    for row in rows:
        item = receipts.setdefault(
            row["batch"],
            dict(
                id=row["batch"],
                shop=row["shop"],
                observed=row["observed"],
                spent=0,
                lines=0,
                printed=row["printed"],
            ),
        )
        item["spent"] += row["cents"]
        item["lines"] += 1
    return list(receipts.values())


def _incomplete(baskets):
    return sum(b["printed"] is not None and b["printed"] != b["spent"] for b in baskets)


def _trend(months, by_month):
    result = []
    for month in months:
        rows = by_month[month]
        categories = Counter()
        for r in rows:
            categories[r["category"]] += r["cents"]
        baskets = _summaries(rows)
        result.append(
            dict(
                month=month,
                receipts=len(baskets),
                spent=sum(categories.values()),
                categories=dict(categories),
                incomplete=_incomplete(baskets),
            )
        )
    return result


class AIRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    month: str
    batch: int | None = Field(None, gt=0)
    offset: int = Field(0, ge=0)
    confirm: bool = False


def selection(month, batch):
    start, end, _ = _period(month, today())
    rows = [r for r in _receipt_lines(start, end) if batch is None or r["batch"] == batch]
    if not rows:
        raise ValueError("Für diese Auswahl ist kein Bon verfügbar.")
    return rows


def market_report(month, batch=None, *, historical=False):
    rows = selection(month, batch)
    context = household.Context()
    if historical:
        return coach_market.historical(rows, context)
    return coach_market.compare(rows, storage.records(), today(), context)


def suggestions(body):
    if not body.confirm:
        raise ValueError("Bitte die Übermittlung der Produktbegriffe bestätigen.")
    return coach_ai.suggest(
        selection(body.month, body.batch), storage.records(), household.Context(), offset=body.offset
    )


def report(month=None, batch=None):
    day = today()
    current = day.strftime("%Y-%m")
    available = _months()
    selected = month or next(iter(available), current)
    start, end, length = _period(selected, day)
    before = start - timedelta(days=1)
    prev_end = before if end.day == length else before.replace(day=min(before.day, end.day))
    first = start
    months = [selected]
    for _ in range(5):
        first = (first - timedelta(days=1)).replace(day=1)
        months.insert(0, first.strftime("%Y-%m"))
    by_month = defaultdict(list)
    history = _receipt_lines(first, end)
    for row in history:
        by_month[row["observed"][:7]].append(row)
    rows = by_month[selected]
    summaries = _summaries(rows)
    prev = [r for r in by_month[months[-2]] if r["observed"] <= prev_end.isoformat()]
    if batch is not None:
        rows = [r for r in rows if r["batch"] == batch]
        if not rows:
            raise ValueError("Dieser Bon ist im gewählten Monat nicht verfügbar.")
        prev = []
    groups, prior = _categorize(rows), _categorize(prev)
    goals = Goals() if batch is not None else Goals.model_validate(storage.settings("coach_goals", {}))
    stats = _totals(rows, goals.total, end.day, length, prev)
    categories = []
    for k, label in products.CATEGORIES.items():
        money = _totals(groups[k], goals.categories.get(k, 0), end.day, length, prior[k])
        if not groups[k] and rows and money["goal"]:
            money["difference"] = -money["pace"]
        categories.append(
            dict(id=k, label=label, lines=len(groups[k]), potential=0, swaps=0, optional=0, **money)
        )
    categories.sort(key=lambda r: -r["spent"])
    context = household.Context()
    catalogue = storage.records()
    tips = _tips(rows, catalogue, context, start, end)
    # Each tip already uses just the latest purchase of a given amount and product.
    # Never add seasonal comparisons, historical prices or duplicate receipts.
    indexed = {c["id"]: c for c in categories}
    for tip in tips:
        if tip["alternative"]:
            target = indexed[tip["receipt"]["category"]]
            target["potential"] += tip["alternative"]["saving"]
            target["swaps"] += 1
        elif tip["option"]:
            indexed[tip["receipt"]["category"]]["optional"] += tip["option"]["saving"]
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
        trend=_trend(months, by_month),
        baskets=summaries,
        batch=batch,
        incomplete=_incomplete([b for b in summaries if batch is None or b["id"] == batch]),
        duplicates=duplicates,
        receipts=len({r["batch"] for r in rows}),
        lines=len(rows),
        stats=stats,
        weekly=round(goals.total / 4.3) if goals.total else None,
        categories=categories,
        stores=dict(stores.most_common()),
        market=coach_market.compare(rows, catalogue, day, context),
        family=coach_trends.analyse(rows, history, catalogue, day, context),
        repeats=_repeat_choices(rows),
        tips=tips,
        next=_next(catalogue, context),
        rules=savings.rules(),
        amounts="Rappen",
        currency="CHF",
    )
