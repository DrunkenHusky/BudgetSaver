"""Read-only public catalogues for Switzerland, without customer credentials.

Migros publishes national in-store offers. Coop publishes online catalogue
prices. OTTO'S publishes dehydrated catalogue pages with sale and comparison
prices separately. We deliberately ignore a competitor's comparison price.
"""

import json
import logging
import re
import time
from email.utils import parsedate_to_datetime
from urllib.parse import quote

import httpx
from bs4 import BeautifulSoup

from config import TZ, today

MIGROS = "https://www.migros.ch"
COOP = "https://www.coop.ch"
OTTOS = "https://www.ottos.ch"
MAX_TERMS = 24
HITS = 28

_SIZE = re.compile(
    r"(?<![\w.,])(?:(\d+)\s*[x×]\s*)?(\d+(?:[.,]\d+)?)\s*"
    r"(kg|g|gramm|liter|ml|cl|dl|l|stück|stk|st|rollen|rol|pcs|kapseln|capsules|cups|tabs|pads)\b",
    re.I,
)


def _size(text):
    """A complete sales pack, e.g. 6 × 1,5 l. Never infer a pack from a unit price."""
    text = re.sub(
        r"(\d+)\s*\+\s*(\d+)\s*(?=kapseln|tabs|rollen|stücke?\b)",
        lambda m: str(int(m[1]) + int(m[2])) + " ",
        text or "",
        flags=re.I,
    )
    m = _SIZE.search(text)
    if not m:
        return 1, "Stk"
    count, amount, unit = m.groups()
    unit = {"gramm": "g", "liter": "l"}.get(unit.lower(), unit.lower())
    if unit not in ("g", "kg", "ml", "cl", "dl", "l"):
        unit = "Stk"
    return round(int(count or 1) * float(amount.replace(",", ".")), 6), unit


def _observed(response):
    """The server date of a cached page is more useful than its download date."""
    try:
        stamp = parsedate_to_datetime(response.headers["date"])
        return min(today(), stamp.astimezone(TZ).date()).isoformat()
    except (ValueError, KeyError, TypeError, OverflowError):
        return today().isoformat()


def _price(product, field):
    data = product.get(field) or {}
    if data.get("currencyIso", "CHF") == "CHF":
        return data.get("value")
    return None


def _coop(p, observed):
    price = _price(p, "price")
    if (
        not price
        or price <= 0
        or not p.get("title")
        or not p.get("code")
        or p.get("available") is False
        or p.get("purchasable") is False
    ):
        return None
    q, unit = _size(f"{p.get('content', '')} {p.get('contentUnit', '')}")
    original = _price(p, "originalPrice")
    discount = bool(original and original > price)
    messages = " · ".join(p.get("listPromotions") or [])
    condition = None
    # For "30% ab 2", price.value is usually the normal single-pack price.
    # Never subtract a calculated loyalty or multi-buy discount from it.
    if p.get("onlyOnlinePromotion") or messages.lower().startswith("online "):
        condition = "Nur online"
    elif p.get("mondovinoClubOfferBadge"):
        condition = "Mondovino Club"
    elif p.get("megaStorePromotion"):
        condition = "Nur Megastore"
    elif discount and (p.get("conditionalPromotionCodes") or p.get("amountToAdd", 1) > 1):
        condition = messages or "Aktionsbedingungen bei Coop prüfen"
    return dict(
        name=p["title"],
        price=price,
        quantity=q,
        unit=unit,
        url=f"{COOP}/de/p/{p['code']}",
        observed=observed,
        image=(p.get("images") or [{}])[0].get("url"),
        category=(p.get("primaryCategory") or {}).get("name"),
        regular=original if discount else None,
        promo=discount or p.get("superprice", False),
        condition=condition,
    )


def _migros(p, observed):
    o = p.get("offer") or {}
    base = (o.get("price") or {}).get("effectiveValue")
    sale = o.get("promotionPrice") or {}
    promo = sale.get("effectiveValue")
    if (
        not (base or promo)
        or not o.get("displayPrice", True)
        or not p.get("title")
        or not p.get("migrosId")
        or p.get("productAvailability") == "ONLINE_ONLY"
    ):
        return []
    image = (p.get("imageTransparent") or (p.get("images") or [{}])[0]).get("url")
    pack = o.get("quantity") or ""
    q, unit = _size(pack)
    # A 12×200 Blatt pack is 12 rolls, not 2,400 pieces or one single roll.
    if re.search(r"wc[- ]?papier|toilettenpapier|klopapier", p["title"], re.I):
        rolls = re.search(r"\b(\d+)\s*[x×]\s*\d+\s*(?:Blatt|Bl\.)", pack, re.I)
        if rolls:
            q, unit = int(rolls[1]), "Stk"
    row = dict(
        name=p["title"],
        quantity=q,
        unit=unit,
        observed=observed,
        image=image.replace("{stack}", "2017-small") if image else None,
        url=f"{MIGROS}/de/product/{p['migrosId']}",
        category=(p.get("breadcrumb") or [{}])[-1].get("name"),
    )
    if not promo or (base and promo >= base):
        return [dict(row, price=base, promo=False)]
    dates = o.get("promotionDateRange") or {}
    conditions = [
        b.get("description")
        for b in o.get("badges", [])
        if b.get("type") not in ("PERCENTAGE_PROMOTION", "PRICE_PROMOTION")
    ]
    condition = " · ".join(x for x in conditions if x) or None
    if sale.get("multiplier", 1) > 1 and not condition:
        condition = f"Ab {sale['multiplier']} Stück"
    rows = [
        dict(
            row,
            price=promo,
            regular=base,
            promo=True,
            condition=condition,
            valid_from=dates.get("startDate"),
            valid_to=dates.get("endDate"),
        )
    ]
    # The same SKU remains available at its base price for smaller baskets.
    if condition and base:
        rows.append(dict(row, price=base, promo=False))
    return rows


def _ottos(p, observed):
    price = _price(p, "price")
    if (
        not price
        or price <= 0
        or not p.get("name")
        or not p.get("url")
        or not p.get("purchasable")
        or (p.get("stock") or {}).get("stockLevelStatus") == "outOfStock"
    ):
        return None
    label = next(
        (x.get("message", {}).get("raw") for x in p.get("productLabels", []) if x.get("style") == "wzText"),
        None,
    )
    q, unit = _size(label if _SIZE.search(label or "") else p["name"])
    n = max(1, int(p.get("minOrderQty", 1)))
    total = _price(p, "minOrderPrice") or round(n * price, 2)
    was = _price(p, "insteadOfPrice")
    main = ((p.get("images") or {}).get("PRIMARY") or [{}])[0]
    image = (main.get("product-thumbnail") or main.get("product-main") or {}).get("url")
    return dict(
        name=(f"{n} × " if n > 1 else "") + p["name"],
        price=total,
        quantity=q * n,
        unit=unit,
        regular=round(was * n, 2) if was and was > price else None,
        promo=bool(was and was > price),
        url=f"{OTTOS}/de/{p['url'].lstrip('/')}",
        observed=observed,
        image=image,
        category=(p.get("categories") or [{}])[-1].get("name"),
    )


def _otto_page(html, observed):
    node = BeautifulSoup(html, "html.parser").select_one("script#ng-state")
    if not node:
        raise ValueError("OTTO’S Produktkatalog fehlt.")

    def groups(value):
        if isinstance(value, dict):
            if isinstance(value.get("products"), list) and "pagination" in value:
                yield from value["products"]
            else:
                for v in value.values():
                    yield from groups(v)
        elif isinstance(value, list):
            for v in value:
                yield from groups(v)

    for p in groups(json.loads(node.get_text())):
        row = _ottos(p, observed)
        if row:
            yield row


def _query_batch(terms):
    # Keep the list local. Each shop query contains one product name only.
    queries = list(
        dict.fromkeys(" ".join(t.split())[:80] for t in terms if t.strip() and t.strip() not in {".", ".."})
    )
    if len(queries) > MAX_TERMS:
        # Rotate the unqueried tail instead of starving it on each scheduled run.
        start = (today().toordinal() * (MAX_TERMS - 1)) % len(queries)
        queries = (queries + queries)[start : start + MAX_TERMS]
    return queries


def _request(client, url, **kwargs):
    r = client.request("POST" if "json" in kwargs else "GET", url, **kwargs)
    r.raise_for_status()
    return r


def _collect_coop(client, queries, only_search=False):
    root = COOP + "/rest/v2/coopathome/products/"
    paths = [(f"search/{quote(term, safe='')}", HITS) for term in queries]
    if not only_search:
        paths.append(("category/m_1011", 100))  # Aktionen
    for i, (path, limit) in enumerate(paths):
        if i:
            time.sleep(0.20)
        try:
            response = _request(client, root + path, params={"language": "de", "pageSize": limit})
            observed = _observed(response)
            for product in response.json()["products"]:
                row = _coop(product, observed)
                if row:
                    yield row
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (400, 404):
                continue
            raise


def _collect_migros(client, queries, only_search=False):
    # Normal anonymous guest session, scoped to this run and to migros.ch.
    guest = _request(client, MIGROS + "/authentication/public/v1/api/guest")
    headers = {"leshopch": guest.headers["leshopch"]}
    ids = []
    for term in queries:
        time.sleep(0.20)
        r = _request(
            client,
            MIGROS + "/onesearch-oc-seaapi/public/v5/search",
            headers=headers,
            json={"query": term, "language": "de", "regionId": "national"},
        )
        ids.extend(r.json().get("productIds", [])[:HITS])
    try:
        if not only_search:
            r = _request(
                client,
                MIGROS + "/product-display/public/web/v2/products/promotion/search",
                headers=headers,
                json={
                    "language": "de",
                    "storeType": "OFFLINE",
                    "region": "national",
                    "warehouse": "1",
                    "period": "CURRENT",
                    "filters": {},
                    "sortOrder": "asc",
                    "sortFields": ["categoryLevel"],
                    "from": 0,
                    "until": 100,
                },
            )
            ids.extend(it["id"] for it in r.json()["items"] if it.get("type") == "PRODUCT")
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code not in (400, 404) or not ids:
            raise
        logging.warning("Migros: Aktionsübersicht nicht verfügbar, verwende Suchtreffer.")
    ids = list(dict.fromkeys(ids))
    for start in range(0, len(ids), 96):
        time.sleep(0.20)
        r = _request(
            client,
            MIGROS + "/product-display/public/v4/product-cards",
            headers=headers,
            json={
                "productFilter": {"uids": ids[start : start + 96]},
                "offerFilter": {
                    "storeType": "OFFLINE",
                    "region": "national",
                    "ongoingOfferDate": today().isoformat() + "T00:00:00",
                },
            },
        )
        observed = _observed(r)
        for p in r.json():
            yield from _migros(p, observed)


# Public category pages are crawlable. OTTO’S excludes its search page, so
# select relevant category pages locally and respect the 10 s crawl delay.
_OTTO_CATEGORIES = (
    (r"milch|haferdrink", "getraenke/milch-vegane-milchalternativen/c/m_103035"),
    (r"nudel|teigwaren|pasta|spaghetti|penne", "lebensmittel/teigwaren/c/m_10101"),
    (r"reis\b", "lebensmittel/reis/c/m_10102"),
    (r"kaffee|espresso", "getraenke/kaffee/c/m_10303"),
    (r"chocolat|schokolade|guetzli|schoggi", "lebensmittel/guetzli-schokolade/c/m_10110"),
    (r"passata|tomatensauce|öl\b|pesto", "lebensmittel/saucen-oel/c/m_10107"),
    (r"mehl|backpulver|konserve", "lebensmittel/vorraete/c/m_10106"),
    (r"toilettenpapier|wc-papier", "haushalt/toilettenpapier/c/m_10201"),
    (r"waschmittel|persil|ariel", "haushalt/waschmittel/c/m_10204"),
    (r"katzen|hunde", "tiernahrung/c/m_10700"),
)


def _collect_ottos(client, queries):
    terms = " ".join(queries).lower()
    paths = ["lebensmittel/c/m_10100"]
    paths.extend(path for pattern, path in _OTTO_CATEGORIES if re.search(pattern, terms))
    paths.extend(["getraenke/c/m_10300", "haushalt/c/m_10200"])
    for i, path in enumerate(paths[:4]):
        if i:
            time.sleep(10)
        try:
            response = _request(client, f"{OTTOS}/de/supermarkt-weine/{path}?pageSize=96")
            yield from _otto_page(response.text, _observed(response))
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 404:
                raise


def fetch(shop: str, terms: list[str], only_search=False, *, issues: list[str] | None = None) -> list[dict]:
    """One bounded read-only refresh. Keep successful pages if a later request fails."""
    collect = {"coop": _collect_coop, "migros": _collect_migros, "ottos": _collect_ottos}[shop]
    rows = {}
    with httpx.Client(timeout=10, headers={"Accept-Language": "de-CH,de;q=0.9"}) as client:
        try:
            kwargs = {"only_search": True} if only_search else {}
            for row in collect(client, _query_batch(terms), **kwargs):
                rows[row["url"], row.get("condition")] = row
        except (httpx.HTTPError, KeyError, ValueError, TypeError) as exc:
            if not rows or only_search:
                raise
            if issues is not None:
                issues.append("Ein Teil der Seiten war nicht verfügbar.")
            logging.warning("%s: Teilabruf mit %s Preisen (%s)", shop, len(rows), type(exc).__name__)
    if not rows and not only_search:
        raise ValueError(f"Keine Preise aus dem Katalog von {shop} erhalten.")
    return list(rows.values())
