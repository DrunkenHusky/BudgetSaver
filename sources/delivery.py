"""Swiss home-delivery catalogue quotes. No basket, customer account or reservation.

Migros supplies a default delivery window and stock for a particular warehouse.
Coop's public, anonymous search only confirms national online availability.
Keep these rows separate from in-store observations and from each other.
"""

import re
import time
from datetime import datetime
from urllib.parse import quote

import httpx

from prices import REVERSE, matches, norm

from .supermarkets import COOP, MIGROS, _coop, _observed, _request, _size

MAX_TERMS = 40
HITS = 32
CHUNK = 160  # Public Migros product-cards requests accept up to 200 UIDs.
_DISPLAY = MIGROS + "/product-display/public"
_SELECTION = MIGROS + "/fulfilment-selector/public/v1/fulfilment-selection"
_RANGE = re.compile(r"(\d+(?:[.,]\d+)?)\s*[–-]\s*(\d+(?:[.,]\d+)?)\s*(kg|g|ml|cl|dl|l)\b", re.IGNORECASE)


class _LocationError(ValueError):
    """An explicit location rejection, distinct from a failed HTTP or JSON request."""


# Search engines mix, for example, fresh salmon with cat food and ready meals.
# Require the product class for ambiguous, unqualified queries. Specific
# named products can still be searched for by their full title.
_CATEGORIES = {
    "brot": r"\bbrote?|weissbrot",
    "milch": "milch|multipacks",
    "eier": "^eier",
    "reis": r"reis\b|risotto",
    "spaghetti": "spaghetti|teigwaren",
    "kaffee": "bohnenkaffee|gemahlen|^kaffee$",
    "rapsol": "öl",
    "butter": "butter|bratfett",
    "mehl": "mehl",
    "lachs": "^(?!geräuchert).*(fisch|lachs)",
    "pouletbrust": "geflügel|poulet|fleisch",
    "gruyere": "gruyère|chäs|käsescheiben",
    "linsen": "linsen|hülsenfrüchte",
    "mozzarella": "mozzarella",
    "haferflocken": "flocken|flakes",
    "bananen": "bananen",
    "apfel": "äpfel",
    "birnen": "birnen",
    "gurken": "^gurken",
    "ruebli": "^(karotten|rüebli)",
    "tomaten": "^tomaten$",
    "broccoli": "broccoli|gemüse",
    "zucchini": "zucchetti|zucchini",
    "zwiebeln": "zwiebeln",
    "kartoffeln": "kartoffeln",
    "toilettenpapier": "toilettenpapier",
}


def _relevant(row, terms):
    name = row["name"]
    category = (row.get("category") or "").lower()
    for term in terms:
        if not matches(term, name):
            continue
        key = norm(term)
        pattern = _CATEGORIES.get(key) or _CATEGORIES.get(REVERSE.get(key))
        if pattern and category and (not re.search(pattern, category) or "charcuterie" in category):
            continue
        return True
    return False


def _queries(terms):
    names = [" ".join(t.split())[:100] for t in terms]
    return list(dict.fromkeys(t for t in names if t not in {"", ".", ".."}))[:MAX_TERMS]


def _name(title, category):
    # Preserve the actual product title, adding a missing product class only
    # when the retailer specifies one unambiguously.
    text = " ".join(title.split())
    kind = None
    if category in {"Toilettenpapier", "Trockenes Toilettenpapier"}:
        kind = "Toilettenpapier"
    elif category in {"Weissbrot", "Dunkles Brot", "Geschnittenes Brot"}:
        kind = "Brot"
    elif re.search(r"geschirrspül|spülmaschinen?", text, re.IGNORECASE) and re.search(
        r"tabs\b", text, re.IGNORECASE
    ):
        kind = "Geschirrspültabs"
    if kind and not re.search(r"\b" + kind + r"\b", text, re.IGNORECASE):
        text += " · " + kind
    return text


def _coop_product(p, observed):
    if (
        p.get("available") is not True
        or p.get("purchasable") is not True
        or p.get("isRetailOnlyProduct")
        or p.get("availabilityUnknown")
        or p.get("reasonNotAvailable") not in (None, "NONE")
        or p.get("deliveryRestrictionMessagesActive")
    ):
        return
    row = _coop(p, observed)
    if not row:
        return
    maximum = p.get("maxQuantity")
    if maximum is not None and int(maximum) <= 0:
        return
    name = _name(row["name"], row["category"])
    pack = f"{p.get('content') or ''} {p.get('contentUnit') or ''}".strip()
    if p.get("contentUnit") == "WG" and "Geschirrspültabs" in name:
        row["quantity"], row["unit"] = _size(f"{p['content']} Stk")
    # A web-only discount is applicable here. A quantity- or membership-
    # dependent reduction does not become unconditional merely by being online.
    condition = None
    if p.get("mondovinoClubOfferBadge"):
        condition = "Mondovino Club"
    elif row["promo"] and p.get("megaStorePromotion"):
        condition = "Nur Megastore"
    elif row["promo"] and (p.get("conditionalPromotionCodes") or (p.get("amountToAdd") or 1) > 1):
        count = p.get("amountToAdd") or 1
        condition = f"Ab {count} Stück" if count > 1 else "Aktionsbedingungen bei Coop prüfen"
    notes = list(p.get("deliveryRestrictionMessages") or [])
    if "/tiefgekuehlt/" in (p.get("categoryPathForTracking") or ""):
        notes.insert(0, "Tiefgekühlt")
    row.update(
        name=name,
        condition=condition,
        product_id=str(p["code"]),
        pack_label=pack or "1 Stück",
        max_packs=int(maximum) if maximum else None,
        variable_weight=bool(p.get("variableAmount") or p.get("salesUnit") == "KGM" or "ca." in name),
        postcode=None,
        warehouse_id=None,
        delivery_start=None,
        delivery_end=None,
        stock_checked=False,
        delivery_note=" · ".join(notes) or None,
    )
    yield row
    if condition and row["regular"]:
        yield dict(row, price=row["regular"], regular=None, promo=False, condition=None)


def _coop_rows(client, queries):
    for i, term in enumerate(queries):
        if i:
            time.sleep(0.20)
        response = _request(
            client,
            COOP + "/rest/v2/coopathome/products/search/" + quote(term, safe=""),
            params={
                "language": "de",
                "pageSize": HITS,
                "query": "availableOnline:true",
            },
        )
        observed = _observed(response)
        data = response.json()
        for product in data["products"][:HITS]:
            yield from _coop_product(product, observed)


def _slot(client, headers, postcode):
    slot = _request(client, _SELECTION, params={"zipCode": postcode}, headers=headers).json()
    if "eComZipCode" not in slot:
        raise RuntimeError("Keine Angaben zum Migros-Lieferort erhalten.")
    # The selector can return a Zurich fallback even for an invalid postcode.
    if (
        slot.get("isLocationGuessed")
        or str(slot.get("eComZipCode")) != postcode
        or slot.get("cooperative") == "national"
    ):
        raise _LocationError("Migros Online konnte diese PLZ nicht als Lieferort bestätigen.")
    if not slot.get("warehouseId") or not slot.get("deliveryRequestKey") or not slot.get("start"):
        raise _LocationError("Für diese PLZ ist derzeit kein Migros-Lieferfenster verfügbar.")
    return slot


def _migros_product(p, stock, slot, observed):
    o = p.get("offer") or {}
    channel = o.get("channel") or {}
    warehouse = slot["warehouseId"]
    if (
        not stock
        or stock.get("warehouseId") != warehouse
        or str(stock.get("productId")) != str(p.get("migrosOnlineId"))
        or channel.get("offerType") != "ONLINE"
        or channel.get("warehouseId") != warehouse
        or p.get("productAvailability") not in {"ONLINE_AND_INSTORE", "ONLINE_ONLY"}
        or not o.get("displayPrice")
        or not p.get("migrosOnlineId")
        or not p.get("title")
    ):
        return
    start = datetime.fromisoformat(slot["start"])
    restrictions = set(p.get("undeliverabilities") or [])
    if restrictions - {"WEEKDAYS_MORNING"}:
        return
    if start.hour < 12 and (o.get("isNotMorningDeliverable") or restrictions):
        return
    base = o.get("price") or {}
    multiplier = max(int(base.get("multiplier") or 1), 1)
    # V2 counts sellable packs. The legacy fields count individual units.
    count = stock.get("quantityV2")
    if count is None:
        count = int(stock.get("quantity") or 0) // multiplier
    limit = o.get("maxOrderableQuantityV2")
    if limit is None and o.get("maxOrderableQuantity") is not None:
        limit = int(o["maxOrderableQuantity"]) // multiplier
    maximum = min(int(count), int(limit)) if limit is not None else int(count)
    if maximum <= 0:
        return

    pack = o.get("quantity") or ""
    if not pack:
        return
    weight = _RANGE.search(pack)
    if weight:
        # Migros quotes the estimated price for the midpoint, not the maximum.
        low, high = [float(n.replace(",", ".")) for n in weight.group(1, 2)]
        if low <= 0 or high < low:
            return
        q, unit = (low + high) / 2, weight[3].lower()
    else:
        q, unit = _size(pack)
    image = (p.get("imageTransparent") or (p.get("images") or [{}])[0]).get("url")
    online_id = str(p["migrosOnlineId"])
    path_categories = p.get("breadcrumb") or [{}]
    category = path_categories[-1].get("name")
    frozen = any(c.get("name") == "Tiefkühlprodukte" for c in path_categories)
    path = str(p["migrosId"]) if p.get("migrosId") else "mo/" + online_id
    row = {
        "name": _name(p["title"], category),
        "category": category,
        "product_id": online_id,
        "quantity": q,
        "unit": unit,
        "pack_label": pack,
        "variable_weight": bool(weight or o.get("isVariableWeight")),
        "image": image.replace("{stack}", "2017-small") if image else None,
        "url": f"{MIGROS}/de/product/{path}",
        "observed": observed,
        "max_packs": maximum,
        "postcode": str(slot["eComZipCode"]),
        "warehouse_id": warehouse,
        "stock_checked": True,
        "delivery_start": slot["start"],
        "delivery_end": slot.get("end"),
        "delivery_note": "Tiefgekühlt" if frozen else None,
    }
    regular = base.get("effectiveValue")
    price = (o.get("promotionPrice") or {}).get("effectiveValue")
    if price and price > 0 and (not regular or price < regular):
        messages = [
            b.get("description") or "Bedingungen bei Migros prüfen"
            for b in (o.get("badges") or [])
            if b.get("type") not in {"PERCENTAGE_PROMOTION", "PRICE_PROMOTION", "NEW", "PARTNER"}
        ]
        dates = o.get("promotionDateRange") or {}
        yield dict(
            row,
            price=price,
            regular=regular,
            promo=True,
            condition=" · ".join(messages) or None,
            valid_from=dates.get("startDate"),
            valid_to=dates.get("endDate"),
        )
        if not messages:
            return
    if regular and regular > 0:
        yield dict(row, price=regular, promo=False, condition=None)


def _migros_rows(client, queries, postcode):
    # Only a short-lived anonymous guest session. No user identity, saved
    # address, cart, or selected slot is read or changed.
    guest = _request(client, MIGROS + "/authentication/public/v1/api/guest")
    headers = {"leshopch": guest.headers["leshopch"]}
    slot = _slot(client, headers, postcode)
    warehouse = slot["warehouseId"]

    def read(path, **body):
        time.sleep(0.20)
        return _request(client, _DISPLAY + path, headers=headers, json=body)

    ids = {}
    for term in queries:
        response = read(
            "/v2/products/search",
            query=term,
            warehouseId=warehouse,
            storeType="ONLINE",
            language="de",
            filters={},
            sortFields=[],
            sortOrder="asc",
            limit=HITS,
            **{"from": 0},
        )
        for item in response.json()["items"][:HITS]:
            if item.get("type") == "PRODUCT":
                ids[item["id"]] = None
    ids = list(ids)
    for start in range(0, len(ids), CHUNK):
        cards = read(
            "/v4/product-cards",
            productFilter={"uids": ids[start : start + CHUNK]},
            offerFilter={"storeType": "ONLINE", "warehouseId": warehouse},
        )
        products = cards.json()
        online_ids = [int(p["migrosOnlineId"]) for p in products if p.get("migrosOnlineId")]
        if not online_ids:
            continue
        stock = read(
            "/v1/stocks",
            migrosOnlineIds=online_ids,
            warehouseId=warehouse,
            deliveryRequestKey=slot["deliveryRequestKey"],
        )
        available = {str(it["productId"]): it for it in stock.json()}
        if any(str(product_id) not in available for product_id in online_ids):
            raise RuntimeError("Migros hat unvollständige Lagerbestände zurückgemeldet.")
        observed = _observed(cards)
        for product in products:
            yield from _migros_product(
                product,
                available.get(str(product.get("migrosOnlineId"))),
                slot,
                observed,
            )


def fetch(shop: str, terms: list[str], postcode: str) -> list[dict]:
    """One bounded quote. Empty results mean no matches, never an interrupted request."""
    if shop not in ("coop", "migros"):
        raise ValueError("Kein unterstützter Schweizer Lieferdienst.")
    postcode = str(postcode).strip()
    if not re.fullmatch("[1-9][0-9]{3}", postcode):
        raise ValueError("Bitte eine vierstellige Schweizer PLZ eingeben.")
    queries = _queries(terms)
    if not queries:
        return []
    with httpx.Client(timeout=10, headers={"Accept-Language": "de-CH,de;q=0.9"}) as client:
        try:
            results = (
                _coop_rows(client, queries) if shop == "coop" else _migros_rows(client, queries, postcode)
            )
            rows = {
                (row["product_id"], row.get("condition")): row for row in results if _relevant(row, queries)
            }
        except _LocationError:
            raise
        except (
            httpx.HTTPError,
            KeyError,
            TypeError,
            AttributeError,
            OverflowError,
            ValueError,
        ):
            raise RuntimeError("Online-Sortiment oder Lagerbestand aktuell nicht abrufbar.") from None
    return list(rows.values())
