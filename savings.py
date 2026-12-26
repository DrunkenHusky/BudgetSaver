"""An explicitly accepted same-store substitution, revalidated for every plan."""

from collections import defaultdict

import coach_products
import prices
import storage


def rules():
    with storage.db() as db:
        rows = db.execute("""SELECT c.id, c.target, c.ceiling, p.quantity, p.unit, p.name, p.shop,
                             p.observed, p.cents FROM coach_rules c JOIN prices p ON p.id=c.id
                             JOIN imports i ON p.batch=i.id
                             WHERE p.source='receipt' AND i.kind='receipt' ORDER BY c.id DESC""")
        return [dict(row) for row in rows]


def save(receipt, option):
    # A rule is tied to an actual receipt line. Forgetting the import removes its authority.
    with storage.db() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT id FROM prices WHERE id=? AND source='receipt'", (receipt["id"],)
        ).fetchone()
        if not row:
            raise ValueError("Der Beleg wurde entfernt.")
        db.execute(
            """DELETE FROM coach_rules WHERE id IN (
           SELECT id FROM prices WHERE shop=? AND name=? AND source='receipt')""",
            (receipt["shop"], receipt["name"]),
        )
        db.execute(
            "INSERT INTO coach_rules(id,target,ceiling) VALUES(?,?,?)",
            (receipt["id"], option["name"], option["total"]),
        )


def forget(rule_id):
    with storage.db() as db:
        db.execute("DELETE FROM coach_rules WHERE id=?", (rule_id,))


class Rules:
    def __init__(self):
        self.entries = defaultdict(dict)
        for rule in rules():
            name, target = rule["name"], rule["target"]
            if not coach_products.comparable(name, target):
                continue
            # Only the exact original title and its generic product family, never a third brand.
            for query in [name, coach_products.family(name)]:
                if query:
                    self.entries[prices.norm(query)].setdefault((rule["shop"], target), rule)

    def targets(self, query):
        return {name for _, name in self.entries.get(prices.norm(query), {})}

    def allowed(self, query, o):
        if not self.entries or o.get("source") not in ("web", "flyer"):
            return False
        rule = self.entries.get(prices.norm(query), {}).get((o["shop"], o["name"]))
        if not rule or prices.UNITS[o["unit"]][0] != prices.UNITS[rule["unit"]][0]:
            return False
        if (
            o["unit"] == "Stk"
            and o["quantity"] <= 1
            and coach_products.family(o["name"]) in {"Eier", "Toilettenpapier", "Geschirrspültabs"}
        ):
            return False
        if "tiefgekuhlt" in prices.norm(o.get("delivery_note") or ""):
            return False
        priced = prices.price_for(rule, o)
        if not priced or priced["total"] > rule["ceiling"]:
            return False
        bought = rule["quantity"] * prices.UNITS[rule["unit"]][1]
        supplied = priced["packs"] * o["quantity"] * prices.UNITS[o["unit"]][1]
        return supplied <= bought * 1.5


def apply(offers, item):
    """Never let a rule increase the requested outlay, revive an expired offer or ignore a new pack size."""
    if not any(o.get("rule") for o in offers):
        return
    cheapest = min(
        (
            o["total"]
            for o in offers
            if o["status"] == "current" and o["confidence"] != "prüfen" and not o.get("rule_only")
        ),
        default=None,
    )
    chosen = []
    for o in offers:
        if not o.get("rule"):
            chosen.append(o)
            continue
        base, multiplier = prices.UNITS[item["unit"]]
        unit, size = prices.UNITS[o["unit"]]
        if (
            o["status"] == "current"
            and base == unit
            and (cheapest is None or o["total"] <= cheapest)
            and o["packs"] * o["quantity"] * size <= item["quantity"] * multiplier * 1.5
        ):
            o.update(match="Sparregel", preference=250, confidence="hoch")
            chosen.append(o)
        elif not o.get("rule_only"):
            chosen.append(o)
        o.pop("rule_only", None)
        o.pop("rule", None)
    offers[:] = chosen
