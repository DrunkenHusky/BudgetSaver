"""Manual same-shop choices only. These never establish an automatic shopping rule."""

import re
from functools import lru_cache

import coach_products
import household
import prices

# Require a product name, not merely a flavour or the word "alkoholfrei".
_TYPES = {
    "beer": r"\b(?:bier (?:lager )?alkoholfrei|alkoholfrei(?:es)? (?:lager ?)?bier)$",
    "pickles": r"\bcornichons$",
    "salami": r"\bsalam[ie](?: (?:nostrano|(?:tipo )?milano))?$",
}
_CAUTION = {
    "beer": "Andere Biersorte. Auf «alkoholfrei» und 500 ml pro Flasche oder Dose achten.",
    "pickles": "Sud und Abtropfgewicht beider Gläser prüfen.",
    "salami": "Andere Salamisorte. Fleischart, Zutaten und Geschmack prüfen.",
}
_SPECIAL = re.compile(
    r"\d|gluten|laktose|lactose|allerg|free from|\baha\b|vega|vegetari|pflanzlich|"
    r"\bohne\b|\bmit\b|zucker|fett|light|halal|koscher|scharf|chili|honig|krauter|senf|"
    r"paprika|pfeffer|knoblauch|truffel|nuss|mandel|wild|rind|schwein|geflue?gel|poulet|truten|"
    r"gerauchert|pizza|snack|sauce|sandwich|chips|salat|panache|radler|mix"
)
_LABEL = re.compile(
    r"\b(?:bio|biosuisse|demeter|organic|naturaplan|knospe|import|schweizer\w*|schweiz|swiss|suisse)\b"
)


@lru_cache(maxsize=20000)
def _type(name):
    title = coach_products._purchase_name(name)
    for kind, pattern in _TYPES.items():
        if re.search(pattern, title) and not (
            _SPECIAL.search(title) or coach_products._FROZEN.search(title)
        ):
            return kind, frozenset(_LABEL.findall(title))
    return None


def _amount(item, kind):
    base, scale = prices.UNITS.get(item["unit"], (None, 0))
    if base != ("l" if kind == "beer" else "kg"):
        return 0
    return round(item["quantity"] * scale, 6)


def candidate(row: dict, catalogue: list[dict], context: household.Context) -> dict | None:
    """Compare whole packs, retaining only a cheaper option that the user can verify."""
    target = _type(row["name"])
    if not target or row.get("source") != "receipt" or context.blocked(row["name"]):
        return None
    kind = target[0]
    need = _amount(row, kind)
    if need <= 0 or (kind == "beer" and need % 500):
        return None

    # A newer price or condition supersedes yesterday's quote, even if it costs more.
    latest = {}
    original = coach_products._purchase_name(row["name"])
    for product in catalogue:
        if product["shop"] != row["shop"] or product["source"] != "web" or not product.get("id"):
            continue
        name = product["name"]
        if _type(name) != target or coach_products._purchase_name(name) == original:
            continue
        url = product.get("url")
        if not url or not url.startswith("https://"):
            continue
        previous = latest.get(url)
        if not previous or (product["observed"], product["id"]) > (previous["observed"], previous["id"]):
            latest[url] = product

    day = prices.today()
    options = []
    for product in latest.values():
        if (
            prices.status(product, day) != "current"
            or product["observed"] > day.isoformat()
            or context.blocked(product["name"])
            or coach_products._FROZEN.search(prices.norm(product.get("delivery_note") or ""))
        ):
            continue
        size = _amount(product, kind)
        if size <= 0 or (kind == "beer" and size != 500):
            continue
        quote = prices.price_for(row, product)
        if not quote or not 0 < quote["total"] < row["cents"]:
            continue
        if product.get("max_packs") is not None and quote["packs"] > product["max_packs"]:
            continue
        extra = round(quote["packs"] * size - need, 6)
        if not 0 <= extra <= need:
            continue
        caution = _CAUTION[kind]
        if extra:
            caution += f" Laut Packungsangabe {extra:g} g mehr."
        options.append(dict(quote, saving=row["cents"] - quote["total"], caution=caution))
    return min(options, key=lambda o: (o["total"], o["per"], o["name"], o["id"]), default=None)
