"""Local constraints and household ranking. Semantic evidence can never supply prices or quantities."""

import re

import household
import prices
import savings
import semantic
import storage

# Do not silently relax explicit constraints, even when a model calls a substitute equivalent.
_EXPLICIT = set(
    "bio vegan vegetarisch laktosefrei glutenfrei zuckerfrei ungesusst entkoffeiniert koffeinfrei vollmilch dinkelmehl basmatireis spaghetti gemahlen bohnen frisch tiefgekuhlt".split()
)
_WASH = re.compile(r"\b(\d{1,3})\s*(?:wasch(?:ungen|gange|ladungen)|wg)\b")


def _constraints(query, product):
    wanted = set(prices.norm(query).split())
    actual = set(prices.norm(product["name"]).split())
    if "tiefgekuhlt" in prices.norm(product.get("delivery_note") or ""):
        actual.add("tiefgekuhlt")
    if actual.intersection({"kaffeebohnen", "bohnenkaffee"}):
        actual.add("bohnen")
    if "frisch" in wanted and "tiefgekuhlt" in actual:
        return False
    # Fresh is often implicit, but frozen cannot be implicit.
    return not ((wanted & _EXPLICIT) - actual - {"frisch"})


class Matcher:
    def __init__(self, queries, channel="local", context=None):
        self.context = context or household.Context()
        self.savings = savings.Rules()
        self.queries = list(dict.fromkeys(queries))
        self.rules = semantic.cached(self.queries, self.context.profile, channel)
        if channel != "local":
            local = semantic.cached(self.queries, self.context.profile)
            # Online-only cards must retain their own decisions; only reuse identical titles.
            for q, known in local.items():
                rule = self.rules.setdefault(q, {})
                rule["term"] = known.get("term") or rule.get("term", "")
                rule["products"] = {**known.get("products", {}), **rule.get("products", {})}
        self.hints = {q: self.context.hints(q) for q in self.queries}

    def extras(self, query):
        rule = self.rules.get(query, {})
        return set(rule.get("products", {})) | set(self.hints.get(query, ())) | self.savings.targets(query)

    def check(self, query, product):
        """A rejected, blocked or uncertain offer cannot enter a basket automatically."""
        name = product["name"]
        if self.context.blocked(name) or not _constraints(query, product):
            return None
        literal = prices.matches(query, name)
        rule = self.rules.get(query, {}) if product["source"] == "web" else {}
        kind = rule.get("products", {}).get(name)
        remembered = self.context.remembered(query, name)
        accepted = self.savings.allowed(query, product)
        if accepted and not literal:
            method = "Sparregel"
        elif remembered:
            method = "Gemerkt"
        elif kind == "reject":
            return None
        elif kind == "alternative":
            if not prices.compatible(query, name):
                return None
            method = "Ersatzvorschlag"
        elif literal:
            method = "Regeln + KI" if kind == "same" else "Regeln"
        elif kind == "same":
            # An independent literal anchor (possibly the expanded query) is required.
            alias = rule.get("term", "")
            anchors = prices._terms(query).intersection(prices.GROUPS)
            if not anchors.issubset(prices._terms(name)) or not prices.compatible(query, name):
                return None
            confirmed = bool(alias and prices.matches(alias, name))
            if anchors and prices._terms(query) - anchors <= _EXPLICIT:
                confirmed = True
            method = "KI-Zuordnung" if confirmed else "Ersatzvorschlag"
        else:
            return None
        score, reasons = self.context.score(query, name)
        return dict(
            match=method,
            confidence="prüfen"
            if method == "Ersatzvorschlag"
            else "mittel"
            if method == "KI-Zuordnung"
            else "hoch",
            reasons=reasons,
            preference=score,
            **({"rule": True, "rule_only": not literal} if accepted else {}),
        )

    def search(self, query, product):
        if self.context.blocked(product["name"]):
            return None
        if not query:
            return {}
        match = self.check(query, product)
        if match:
            return match
        if prices.norm(query) in prices.norm(product["name"]):
            return dict(match="Texttreffer", confidence="prüfen", preference=0, reasons=[])
        return None


def annotate(offers, max_premium, item):
    """Use whole-pack prices as the ceiling even if the family likes a more expensive brand."""
    savings.apply(offers, item)
    low = min(
        (o["total"] for o in offers if o["status"] == "current" and o["confidence"] != "prüfen"),
        default=None,
    )
    for o in offers:
        if low is not None and o["status"] == "current" and o["preference"]:
            if o["total"] * 100 > low * (100 + max_premium):
                o["preference"] = 0
                o["over_budget"] = True
            elif o["total"] > low:
                o["premium"] = o["total"] - low
        # Only derive a laundry cost from an explicit number of washes, never from weight.
        if "waschmittel" in prices.norm(o["name"]):
            match = _WASH.search(prices.norm(o["name"] + " " + (o.get("pack_label") or "")))
            if match and int(match[1]):
                o["per_wash"] = round(o["cents"] / int(match[1]))
    offers.sort(key=priority)


def priority(o):
    return (
        o.get("confidence") == "prüfen",
        -o.get("preference", 0),
        o["total"],
        o["per"],
        o["shop"],
        o["name"],
    )


def filtered_history(item, days, context):
    offers = storage.records(days, item)
    if context.profile.avoid:
        offers = [o for o in offers if not context.blocked(o["name"])]
    return prices.history(item, offers, days)
