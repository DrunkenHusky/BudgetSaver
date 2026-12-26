"""Swiss retailers' public, server-rendered German product lists. No user data in URLs."""

from __future__ import annotations

import html
import json
import logging
import re
import time
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import httpx

ZURICH = ZoneInfo("Europe/Zurich")
ORIGINS = {
    "aldi": "https://www.aldi-suisse.ch",
    "lidl": "https://www.lidl.ch",
    "denner": "https://www.denner.ch",
}

# Fetch catalogue pages, never one request per product. Prioritise shopping-list categories locally.
ALDI_DAIRY = "/de/produkte/milchprodukte-eier/k/1588161418433059"
ALDI_CATEGORIES = {
    "vorraete/grundnahrungsmittel": "reis|pasta|nudel|teigware|spaghetti",
    "brot-backwaren": "brot|toast|zopf|gipfel",
    "fruehstueck": "honig|hafer|müesli|konfi",
    "fleisch": "poulet|fleisch|rind|wurst|schinken",
    "vorraete/backzutaten": "mehl|zucker|hefe",
    "alkoholfreie-getraenke": "wasser|kaffee|saft|getränk|tee",
    "alkoholfreie-getraenke/alkoholfreie-weine-spirituosen-biere": "alkoholfrei|bier",
    "fleisch/charcuterie-wurstwaren": "schinken|wurst|salami|charcuterie",
    "tiefpreisversprechen": "tiefpreis",
    "gekuehlte-produkte": "pizza|teig",
    "vorraete/dressings-oele-saucen": "öl|sauce|essig",
    "gesundheit-koerperpflege-baby": "baby|windel|pflege|zahnpasta|seife",
    "vorraete/konserven": "konserve|mais|bohnen|tomate|erbsen",
    "tiefgekuehlte-produkte": "tiefkühl|glace|pommes",
    "fisch": "lachs|fisch|forelle",
    "haushalt-wohnen": "papier|tücher|wasch|putz",
    "vegetarisch-vegan": "vegan|tofu|vegetarisch",
    "suessigkeiten-snacks": "schoko|chips|nüsse|guetzli",
    "vorraete/gewuerze": "salz|pfeffer|gewürz",
    "vorraete/bouillons-suppen": "suppe|bouillon",
}
LIDL_CATEGORIES = (
    "fruechte-gemuese/h10071012",
    "kaese-milchprodukte-eier/h10095761",
    "baeckerei/h10096086",
    "fleisch-gefluegel/h10095752",
    "lebensmittelvorrat/h10096095",
    "cerealien-aufstriche/h10096153",
    "getraenke/h10071022",
    "fisch-meeresfruechte/h10071050",
    "kaffee-tee-kakao/h10071683",
    "tiefkuehlkost-gefrorene-lebensmittel/h10071049",
    "fertiggerichte/h10071020",
    "haushalt/h10096287",
    "baby-kinder/h10096283",
    "gesundheit-pflege/h10096275",
    "suesswaren-snacks/h10096205",
)
DENNER_PAGES = (
    "aktionen/aktuelle-aktionen",
    "entdecken/fruechte-und-gemuese",
    "entdecken/ip-suisse-produkte",
    # General staple searches. Never send Orbit item names or notes to Denner.
    *(
        "search/products?q=" + q
        for q in (
            "Butter",
            "Eier",
            "Joghurt",
            "Mozzarella",
            "Kaffee",
            "Poulet",
            "Spaghetti",
        )
    ),
    *(
        "entdecken/produkte-highlights/" + slug
        for slug in (
            "notvorrat",
            "bio-produkte",
            "fondue-und-raclette",
            "vegetarisch-vegan",
            "functional-food",
            "kaffeekapseln-denner",
            "ecoma",
            "isana-pflegeprodukte",
            "prokudent-pflegeprodukte",
            "alterra-pflegeprodukte",
        )
    ),
)


def _stamp(ts):
    return datetime.fromtimestamp(ts, ZURICH).date().isoformat() if ts else None


def _old_price(raw, current):
    # Swiss typography: –.95 means CHF 0.95, 4.– means CHF 4.00.
    text = (raw or "").replace("CHF", "").strip().replace("–", "0")
    if re.fullmatch(r"\d+([.,]\d{1,2})?", text):
        price = float(text.replace(",", "."))
        if price > current:
            return price
    return None


_SIZE = re.compile(
    r"(?<![\w.,])(?:(\d+)\s*[x×]\s*)?(\d+(?:[.,]\d+)?)\s*(kg|g|ml|cl|dl|liter|l|stück|stk|kapseln|rollen|pads)\b",
    re.I,
)


def _size(text: str):
    """Only parse a definite price basis. 'ca. 900 g, per 100 g' costs the listed price per 100 g."""
    text = re.split(r"\b(?:pro|per)\s+", text or "", flags=re.I)[-1].strip().lower()
    if re.match(r"^(kg|liter|l|stück|stk)\b", text):
        text = "1 " + text
    if re.search(r"\d\s*[-–/]\s*\d", text):
        return None
    matches = _SIZE.findall(text)
    if matches:
        count, amount, unit = matches[-1]
        quantity = int(count or 1) * float(amount.replace(",", "."))
        # Some live listings literally specify e.g. 750 kg of muesli. Don't guess the intended unit.
        if 0 < quantity <= {"kg": 50, "liter": 50, "l": 50, "dl": 500, "cl": 5000}.get(unit, 50000):
            if unit in {"stück", "stk", "kapseln", "rollen", "pads"}:
                return quantity, "Stk"
            return quantity, "l" if unit == "liter" else unit
    return None


def _nuxt_table(page):
    match = re.search(r'<script\b[^>]*\bid="__NUXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    return json.loads(match[1]) if match else []


def _nuxt_products(page):
    """Resolve only the product records in Nuxt's flattened JSON table. Never evaluate JS."""
    data = _nuxt_table(page)

    def read(ref, depth=3):
        if type(ref) is not int or ref < 0 or ref >= len(data):
            return None
        value = data[ref]
        if isinstance(value, dict):
            return {k: read(v, depth - 1) for k, v in value.items()} if depth else {}
        if isinstance(value, list):
            return [read(v, depth - 1) for v in value] if depth else []
        return value

    for i, value in enumerate(data):
        if isinstance(value, dict) and {"price", "sku", "name"} <= value.keys():
            yield read(i)


def _aldi(page):
    for p in _nuxt_products(page):
        price = p.get("price") or {}
        cents = price.get("amountRelevant")
        if p.get("discontinued") or not cents or price.get("currencyCode") != "CHF":
            continue
        size = _size(p.get("sellingSize"))
        if not p.get("sellingSize") and p.get("quantityUnit") == "kg" and not p.get("isRandomWeight"):
            size = (1, "kg")
        slug = p.get("urlSlugText")
        if not size or not slug:
            continue
        name = p["name"].strip()
        brand = p.get("brandName")
        if brand and not name.casefold().startswith(brand.casefold()):
            name = f"{brand} {name}"
        category = (p.get("categories") or [{}])[0].get("name")
        image = (p.get("assets") or [{}])[0].get("url") or ""
        # "amountRelevant" is per approximate pack, "amount" may instead be per kg.
        regular = None if p.get("isRandomWeight") else _old_price(price.get("wasPriceDisplay"), cents / 100)
        regional = re.search(r"\b(?:Ostschweiz|Westschweiz|Tessin|Zentralschweiz)\b", name, re.I)
        yield dict(
            name=name,
            price=cents / 100,
            quantity=size[0],
            unit=size[1],
            url=f"{ORIGINS['aldi']}/de/produkt/{slug}-{p['sku']}",
            image=image.replace("{width}", "232").replace("{slug}", slug) or None,
            category=category,
            promo=bool(regular or category == "Aktionen"),
            valid_from=p.get("onSaleDate"),
            regular=regular,
            condition=regional[0] if regional else None,
        )


def _denner_more(page):
    table = _nuxt_table(page)
    for record in table:
        if isinstance(record, dict) and {"currentPage", "totalPages", "resultsPerPage"} <= record.keys():
            return table[record["currentPage"]] == 1 and table[record["totalPages"]] > 1
    return False


def _denner_promotions(client, page_number):
    # Public "Weitere Produkte anzeigen" on the weekly promotions page. This POST is a read.
    return client.post(
        "/nuxt-api/promotions",
        json={
            "lang": "de",
            "promoFlag": "promo_current_week",
            "facetName": None,
            "facetValue": None,
            "page": page_number,
            "hitsPerPage": 24,
            "sort": None,
            "includeHighlights": False,
        },
    )


def _denner(page):
    for p in _nuxt_products(page) if isinstance(page, str) else page:
        price, path = p.get("price"), p.get("itemUrl") or ""
        if not price or not path.startswith("/de/aktionen/") or p.get("isAssortmentPromotion") == "true":
            continue
        name, desc = p["name"].strip(), (p.get("nameSubline") or "").strip()
        size = _size(desc)
        if re.search(r"\b(?:freiland|bodenhaltungs)?eier\b", name, re.I) and (
            count := re.search(r"(\d+)\s*[x×]\s*\d+", name + " " + desc, re.I)
        ):
            size = (int(count[1]), "Stk")
        # For variable weight Denner only specifies an unambiguous basis with 'per ...'.
        if not size or (
            re.search(r"\bca\.", desc, re.I) and "per " not in desc.lower().replace("\xa0", " ")
        ):
            continue
        note = p.get("footnote") or ""
        if not note and (
            regional := re.search(
                r"\b(?:Ostschweiz|Westschweiz|Tessin|Zentralschweiz)(?:er)?\b", name, re.I
            )
        ):
            note = regional[0]
        # "Ab 23.04.2026" is also used for regular product availability.
        label = p.get("promotionLabel") or ""
        promo = bool((label and not label.lower().startswith("ab ")) or p.get("has_discount") == "true")
        # A "Konkurrenzvergleich" isn't a former price at Denner.
        regular = (
            None if "konkurrenz" in note.lower() else _old_price(p.get("insteadPriceFormatted"), price)
        )
        condition = " · ".join(part.strip() for part in note.split("|") if "konkurrenz" not in part.lower())
        yield dict(
            name=name,
            price=price,
            quantity=size[0],
            unit=size[1],
            category=p.get("_tracking_item_category2"),
            url=ORIGINS["denner"] + path,
            image=p.get("thumbnailUrl"),
            promo=promo,
            regular=regular,
            valid_from=_stamp(p.get("promotionFrom")) if label or promo else None,
            valid_to=_stamp(p.get("promotionTo")) if promo else None,
            condition=condition or None,
        )


def _lidl(page):
    for value in re.findall(r'\bdata-grid-data="([^"]+)"', page):
        try:
            p = json.loads(html.unescape(value))
        except ValueError:
            continue
        path = p.get("canonicalUrl") or ""
        if not p.get("store") or p.get("preventSelling") or not path.startswith("/p/de-CH/"):
            continue
        info = p.get("keyfacts") or {}
        desc = html.unescape(re.sub(r"<[^>]*>", " ", info.get("description") or ""))
        line = re.search(r"\bpro\s+([^\n]*?)(?:\s{2,}|$)", desc, re.I)
        size = _size(line[1]) if line else None
        if not size:
            continue
        region = re.search(r"nur (?:in|im) [^()]+?gültig", p["fullTitle"] + " " + desc, re.I)
        offers = [(p.get("price") or {}, None)] + [
            (card["price"], "Lidl Plus") for card in (p.get("lidlPlus") or []) if card.get("price")
        ]
        for offer, card in offers:
            price = offer.get("price")
            if not price or (offer.get("currencyCode") or offer.get("displayedCurrency")) != "CHF":
                continue
            regular = _old_price(str(offer.get("oldPrice")), price)
            yield dict(
                name=p["fullTitle"],
                price=price,
                quantity=size[0],
                unit=size[1],
                url=ORIGINS["lidl"] + path,
                image=p.get("image"),
                category=(info.get("wonCategoryPrimary") or "").split("/")[-1],
                promo=bool(card or regular or (offer.get("discount") or {}).get("discountText")),
                valid_from=_stamp(p.get("storeStartDate")),
                valid_to=_stamp(p.get("storeEndDate")),
                observed=_stamp(p.get("renderedTs")),
                regular=regular,
                condition=" · ".join(filter(None, (card, region[0] if region else None))) or None,
            )


def _aldi_pages(page: str, terms: list[str], today: date):
    # Use only actual category/date links in ALDI's public navigation (never /tools or ?q=).
    links = dict(re.findall(r'href="/de/produkte/([\w/-]+)/k/(\d+)"', page))
    dates = sorted(
        set(re.findall(r'href="/de/aktionen-und-angebote/(\d{4}-\d{2}-\d{2})"', page)), reverse=True
    )
    for day in dates:
        if (today - timedelta(days=6)).isoformat() <= day <= today.isoformat():
            yield "/de/aktionen-und-angebote/" + day
    query = " ".join(terms).casefold()
    for key in sorted(ALDI_CATEGORIES, key=lambda k: not re.search(ALDI_CATEGORIES[k], query)):
        if key in links:
            yield f"/de/produkte/{key}/k/{links[key]}"


def fetch(shop: str, terms: list[str], *, issues: list[str] | None = None) -> list[dict]:
    """One bounded batch per shop. Stop on throttling, preserve good pages on partial failure."""
    parse = {"aldi": _aldi, "lidl": _lidl, "denner": _denner}[shop]
    queue = {
        "aldi": [ALDI_DAIRY],
        "lidl": ["/h/de-CH/" + slug for slug in LIDL_CATEGORIES],
        "denner": ["/de/" + slug for slug in DENNER_PAGES],
    }[shop]
    rows = {}
    today = datetime.now(ZURICH).date()
    deadline = time.monotonic() + 45
    failures = 0
    with httpx.Client(
        base_url=ORIGINS[shop], timeout=8, headers={"User-Agent": "Rappen/1.0 (private price comparison)"}
    ) as client:
        for index, path in enumerate(queue):
            if index >= (30 if shop == "denner" else 26) or time.monotonic() >= deadline or failures >= 3:
                break
            if index:
                time.sleep(0.45)
            try:
                # Only the Denner weekly grid queues numeric pages. Other entries are GET paths.
                result = _denner_promotions(client, path) if isinstance(path, int) else client.get(path)
                if result.status_code in {401, 403, 429}:
                    if issues is not None:
                        issues.append("Der Händler hat weitere Anfragen abgelehnt.")
                    break
                result.raise_for_status()
                observed = (
                    parsedate_to_datetime(result.headers["date"]).astimezone(ZURICH).date()
                    if "date" in result.headers
                    else today
                )
                if isinstance(path, int):
                    payload = result.json()
                    page, stats = payload["items"], payload["stats"]
                    if stats["currentPage"] != path:
                        continue
                    if path < min(stats["totalPages"], 12):
                        queue.insert(index + 1, path + 1)
                else:
                    page = result.text
                    if shop == "denner" and index == 0 and _denner_more(page):
                        queue.insert(1, 2)
                if shop == "aldi":
                    if index == 0:
                        queue.extend(_aldi_pages(page, terms, today))
                    base = path.split("?")[0]
                    for extra in re.findall(r'href="(' + re.escape(base) + r'\?page=\d+)"', page):
                        if extra not in queue:
                            queue.append(extra)
                for row in parse(page):
                    if not row.get("observed"):
                        row["observed"] = observed.isoformat()
                    # Prefer dated Denner weekly offers over an undated duplicate in another list.
                    key = (row["url"].split("?")[0], row["quantity"], row["unit"], row.get("condition"))
                    rows.setdefault(key, row)
                failures = 0
            except (httpx.HTTPError, ValueError, TypeError, IndexError, KeyError, OverflowError) as exc:
                logging.warning("%s %s: %s", shop, path, type(exc).__name__)
                if issues is not None:
                    category = "Baby & Kinder" if shop == "lidl" and "/baby-kinder/" in str(path) else ""
                    issues.append(
                        f"{category} nicht verfügbar."
                        if category
                        else "Ein Teil der Seiten war nicht verfügbar."
                    )
                failures += 1
    if not rows:
        raise RuntimeError(f"{shop}: Keine verwertbaren Preise auf den Händlerseiten.")
    return list(rows.values())
