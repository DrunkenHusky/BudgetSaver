"""Optional local checks of incomplete receipt labels. Never send receipts to a shop."""

import re
from collections import defaultdict

import prices
import storage


def extract_with_catalogue(data, filename, kind):
    import documents

    proposal = documents.extract(data, filename, kind)
    refs = proposal.pop("catalogue_refs", None)
    if kind == "receipt" and proposal.get("shop") == "aldi" and refs and any(refs):
        enrich(proposal, refs, storage.records())
    return proposal


def _agrees(title, product):
    words = prices.norm(title).split()
    reference = prices.norm(product).split()
    # The retailer's frozen line can replace the TK qualifier only when the
    # exact SKU and price independently matched. Keep special requirements.
    if words[:1] == ["tk"] and reference[:2] == ["all", "seasons"]:
        words = words[1:]
    if not any(len(w) >= 5 and w.isalpha() for w in words):
        return False
    # Hyphenation (e.g. a compound split into two words) and abbreviated
    # participles are common. Do not discard other tokens like Bio or Zero.
    combined = set(reference) | {a + b for a, b in zip(reference, reference[1:], strict=False)}
    return all(
        w in combined
        or (w == "ger" and "gerieben" in reference)
        or (len(w) >= 6 and any(v == w + "g" for v in reference))
        for w in words
    )


def enrich(proposal, refs, offers):
    """Only a unique exact retailer code, pack cost and matching description can supply a size."""
    index = defaultdict(dict)
    day = prices.today()
    for product in offers:
        if (
            product["shop"] != "aldi"
            or product["source"] != "web"
            or product["observed"] > day.isoformat()
            or prices.status(product, day) != "current"
        ):
            continue
        m = re.fullmatch(
            r"https://www\.aldi-suisse\.ch/de/produkt/[^/?]+-0{12}(\d{6})", product.get("url") or ""
        )
        if not m or product["unit"] == "Stk":
            continue
        key = product["name"], product["quantity"], product["unit"], product["cents"]
        index[m[1]][key] = product
    filled = []
    for i, (item, ref) in enumerate(zip(proposal["items"], refs, strict=True)):
        if not ref or item.get("promo"):
            continue
        options = index.get(ref[0], {})
        if len(options) != 1:
            continue
        product = next(iter(options.values()))
        if product["cents"] * ref[1] != round(item["price"] * 100):
            continue
        # Keep restrictions in the receipt name. Never treat a word like
        # 'Bio' on its own as sufficient evidence to replace a title.
        words = set(prices.norm(item["name"]).split())
        catalogued = set(prices.norm(product["name"]).split())
        if not _agrees(item["name"], product["name"]):
            continue
        quantity = round(product["quantity"] * ref[1], 6)
        if not 0 < quantity <= 100000 or len(product["name"]) > 120:
            continue
        if item["unit"] == "Stk":
            if item["quantity"] != ref[1]:
                continue
        else:
            # A size was printed. Only expand a truncated label if the size
            # and the SKU independently agree, including for multiple packs.
            unit, factor = prices.UNITS[item["unit"]]
            base, scale = prices.UNITS[product["unit"]]
            if unit != base or round(item["quantity"] * factor, 6) != round(quantity * scale, 6):
                continue
            if words == catalogued:
                continue
        if prices.norm(item["name"]).startswith("tk "):
            # Preserve the explicit receipt qualifier for seasonal checks.
            if item["unit"] != "Stk":
                continue
        else:
            item["name"] = product["name"]
        item["unit"] = product["unit"]
        item["quantity"] = quantity
        filled.append(i)
    if filled:
        proposal["catalogue_rows"] = filled
        proposal["warnings"].append(
            f"{len(filled)} Artikel wurden mit dem ALDI-Katalog ergänzt. Bitte markierte Positionen mit der Packung vergleichen."
        )
