"""Compare whole purchasable packs in integer centimes. Never impute a missing price."""

import re
import unicodedata
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from itertools import combinations
from math import ceil, isfinite

from config import SHOPS, today

UNITS = {
    "kg": ("kg", 1000),
    "g": ("kg", 1),
    "l": ("l", 1000),
    "dl": ("l", 100),
    "cl": ("l", 10),
    "ml": ("l", 1),
    "Stk": ("Stk", 1),
}


def unit_name(s):
    u = (s or "").strip().lower().rstrip(".")
    return {
        "liter": "l",
        "litre": "l",
        "gramm": "g",
        "kilo": "kg",
        "kilogramm": "kg",
        "stk": "Stk",
        "stück": "Stk",
        "stueck": "Stk",
        "pcs": "Stk",
        "st": "Stk",
        "": "Stk",
    }.get(u, u)


def cents(price):
    if not 0 < float(price) <= 10000:
        raise ValueError("Ungültiger Preis.")
    return int((Decimal(str(price)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


@lru_cache(maxsize=50000)
def norm(text):
    s = unicodedata.normalize("NFKD", text.casefold()).encode("ascii", "ignore").decode()
    return " ".join(re.findall("[a-z0-9]+", s))


# Whole-word synonyms. A generic list entry may be filled with different brands.
GROUPS = {
    "bananen": ["banane", "bananen"],
    "ruebli": ["karotten", "karotte", "ruebli", "rubli", "mohren", "mohre", "ruebli"],
    "tomaten": ["tomate", "rispentomaten", "fleischtomaten", "cherrytomaten", "tomaten"],
    "apfel": ["apfel", "apfeln", "aepfel"],
    "gurken": ["gurke", "gurken", "salatgurke", "salatgurken"],
    "kartoffeln": ["kartoffeln", "kartoffel", "erdapfel"],
    "zucchini": ["zucchetti", "zucchini"],
    "peperoni": ["peperoni", "paprika"],
    "zwiebeln": ["zwiebel", "zwiebeln"],
    "erdbeeren": ["erdbeere", "erdbeeren"],
    "avocado": ["avocado", "avocados"],
    "zitrone": ["zitrone", "zitronen"],
    "orangen": ["orangen", "orange"],
    "heidelbeeren": ["heidelbeeren", "blaubeeren"],
    "birnen": ["birnen", "birne"],
    "trauben": ["trauben", "tafeltrauben"],
    "eier": ["ei", "eier", "freilandeier", "bodenhaltungseier", "frischeier"],
    "butter": ["butter", "vorzugsbutter", "kochbutter", "tafelbutter", "molkenbutter", "markenbutter"],
    "brot": [
        "brot",
        "halbweissbrot",
        "weissbrot",
        "ruchbrot",
        "bauernbrot",
        "vollkornbrot",
        "rusticobrot",
        "dinkelbrot",
    ],
    "joghurt": ["joghurt", "jogurt", "yogurt", "yoghurt", "naturejoghurt"],
    "pasta": ["pasta", "spaghetti", "penne", "teigwaren", "fusilli", "spirelli", "hornli", "nudeln"],
    "haferflocken": ["haferflocken", "haferflockli"],
    "pouletbrust": [
        "pouletbrust",
        "pouletbrustfilet",
        "pouletbrustfilets",
        "pouletbrustchen",
        "hahnchenbrust",
    ],
    "milch": [
        "milch",
        "vollmilch",
        "drinkmilch",
        "magermilch",
        "teilentrahmte milch",
        "trinkmilch",
        "pastmilch",
    ],
    "reis": ["reis", "basmatireis", "jasminreis", "langkornreis", "parboiledreis"],
    "mehl": ["mehl", "weissmehl", "weizenmehl", "zopfmehl", "dinkelmehl", "halbweissmehl"],
    "kaffee": ["kaffee", "kaffeebohnen", "bohnenkaffee"],
    "zucker": ["zucker", "kristallzucker", "feinkristallzucker"],
    "kase": ["kase", "gruyere", "emmentaler", "gouda", "appenzeller", "tilsiter"],
    "mozzarella": ["mozzarella", "mozzarelline"],
}
REVERSE = {k: v for v, a in GROUPS.items() for k in a}
NOT_FOOD = set(
    "ravioli saft smoothie chips sauce pizza glace suppe salat getrank kuchen schokolade purée puree bonbons eis schoko quetschie nektar riegel pulver dessert musli torte keks schoggi drink sirup konfiture brotaufstrich brei gewurz pesto gehackt getrocknet gefroren getrocknete getrockneter tiefgekuhlt fruchtsnack farmatura gerichte gehackte geraffelt streichcreme fladenbrot fruchtgummi schokoladen tagliatelle uberraschungs sonnenpflege body pflege lsf kosmetik lotion krautspezialitaten rotkraut".split()
)
FRUIT_EXCLUDE = set(
    "chirat joffy hugo party pops scheiben rondellen koscher blévita blevita hundesnack kuchenstuck rortli vide dampf gedampft flips dar vida mineralwasser wasser volvic milchbrei fruchtschnitten monaten monat jahren babybio hipp quetschbeutel cracker joghurt jogurt quark fruchtequark fruchtriegel fruchtchips zauberriegel gerieben gemusebanane platanos gummis mit stange sauer essig gewurzgurken essiggurken fix selber knusper rohschinken sauce frittes flocken nesseln apfelmark pommes wedges stock rosti gnocchi gratin salzig puree gewurz frier panade".split()
)
PAIR_EXCLUDE = {
    "butter": "sel joghurt chicken mit mehl rama laugenspitz brezel laugenbrezel erdnuss peanut gesalzen krauter truffel croissant gipfel zopf mandel bretzel vegan pflanzlich".split(),
    "milch": "ziegen hafer soja vegan mandel schokoladen kaffee kondens kakao latte yoghurt joghurt drinkpulver".split(),
    "eier": "picnic gekocht gekochte gefarbt pic nic picknick surprise teigwaren spaghetti".split(),
    "joghurt": "dressing sauce".split(),
    "kaffee": "kapseln getrank kapsel".split(),
    "tomaten": "passiert geschalt pelati tomatenmark passierte geschalte gewurfelt dosen".split(),
    "zucker": ["vanillin", "vanille"],
    "mehl": ["mit", "teig"],
    "ruebli": ["mit", "erbsen"],
    "mozzarella": ["mit", "pizza", "tomaten"],
    "apfel": "essig zimt mus schorle".split(),
}


@lru_cache(maxsize=120000)
def matches(query, name):
    q, n = norm(query), norm(name)
    if not q or not n:
        return False
    if q == n:
        return True
    words = set(n.split())
    requested = set(q.split())
    if (words & NOT_FOOD) - requested:
        if not ("milch" in requested and words & NOT_FOOD == {"drink"}):
            return False
    fresh = {
        "bananen",
        "apfel",
        "tomaten",
        "gurken",
        "ruebli",
        "kartoffeln",
        "zucchini",
        "orangen",
        "birnen",
        "zitrone",
        "trauben",
        "erdbeeren",
        "zwiebeln",
        "avocado",
        "heidelbeeren",
    }
    if any(REVERSE.get(k, k) in fresh for k in requested) and words.intersection(FRUIT_EXCLUDE) - requested:
        return False
    for key in requested:
        group = REVERSE.get(key, key)
        if (words & set(PAIR_EXCLUDE.get(group, []))) - requested:
            return False
        if key in words:
            continue
        if key != group and group in ("milch", "pasta", "mehl", "brot", "kaffee", "reis", "kase", "butter"):
            return False
        if not words.intersection(GROUPS.get(group, [])):
            return False
    return True


def offer(data, shop, source="web"):
    if shop not in SHOPS:
        raise ValueError("Unbekannter Laden.")
    name = " ".join(str(data["name"] or "").split())[:210]
    if not name:
        raise ValueError("Artikelname fehlt.")
    price = cents(data["price"])
    if price <= 0:
        raise ValueError("Preis zu klein.")
    unit = unit_name(data.get("unit"))
    quantity = float(data.get("quantity", 1))
    if unit not in UNITS or not 0 < quantity <= 100000 or not isfinite(quantity):
        raise ValueError(f"Ungültige Menge für {name}.")
    observed = date.fromisoformat(data.get("observed") or today().isoformat())
    start = date.fromisoformat(data["valid_from"]) if data.get("valid_from") else observed
    end = date.fromisoformat(data["valid_to"]) if data.get("valid_to") else None
    if end and data.get("valid_from") and end < start:
        raise ValueError("Zeitraum ungültig.")
    if observed > today():
        raise ValueError("Das Erfassungsdatum liegt in der Zukunft.")
    if source == "web" and not (data.get("url") or "").startswith("https://"):
        raise ValueError("Quellenlink fehlt.")
    return dict(
        shop=shop,
        name=name,
        cents=price,
        quantity=quantity,
        unit=unit,
        observed=observed.isoformat(),
        valid_from=start.isoformat() if data.get("valid_from") else None,
        valid_to=end.isoformat() if end else None,
        source=source,
        promo=bool(data.get("promo") or source == "flyer"),
        condition=data.get("condition") or None,
        regular=cents(data["regular"])
        if data.get("regular") and float(data["regular"]) > float(data["price"])
        else None,
        url=data.get("url") if source == "web" else None,
        image=data.get("image")
        if source == "web" and str(data.get("image")).startswith("https://")
        else None,
    )


def status(o, day):
    if o["source"] == "receipt":
        return "receipt"
    if o["valid_from"] and o["valid_from"] > day.isoformat():
        return "future"
    if o["valid_to"]:
        if o["valid_to"] < day.isoformat():
            return "expired"
    elif (day - date.fromisoformat(o["observed"])).days > (0 if o["promo"] else 2):
        return "expired"
    if o["condition"]:
        return "conditional"
    return "current"


def price_for(item, o):
    if item["unit"] not in UNITS:
        return None
    need, factor = UNITS[item["unit"]]
    base, size = UNITS[o["unit"]]
    # Stk denotes complete retail packs for non-countable products.
    if (
        item["unit"] == "Stk"
        and base != "Stk"
        and not set(norm(item["name"]).split()).intersection(GROUPS["eier"])
    ):
        packs = ceil(item["quantity"])
    elif need == base:
        packs = ceil(round(item["quantity"] * factor / (o["quantity"] * size), 9))
    else:
        return None
    packs = max(1, packs)
    return {
        **o,
        "packs": packs,
        "total": o["cents"] * packs,
        "base": base,
        "per": round(o["cents"] * (1 if base == "Stk" else 1000) / (o["quantity"] * size)),
    }


def comparison(item, offers, day=None):
    day = day or today()
    candidates = []
    for o in offers:
        if not matches(item["name"], o["name"]):
            continue
        choice = price_for(item, o)
        if choice:
            choice["status"] = status(o, day)
            candidates.append(choice)
    candidates.sort(key=lambda x: (x["total"], x["per"], x["shop"], x["name"]))
    return candidates


def history(item, offers, days=90):
    day = today()
    start = (day - timedelta(days=days - 1)).isoformat()
    options = comparison(item, (o for o in offers if o["observed"] >= start), day)
    by_day = {}
    for o in options:
        if o["status"] in ("conditional", "future") or o["condition"]:
            continue
        by_day.setdefault((o["observed"], o["shop"]), o)
    points = sorted(by_day.values(), key=lambda o: o["observed"])
    shops = []
    for shop in SHOPS:
        series = [o for o in points if o["shop"] == shop]
        if series:
            shops.append(
                dict(
                    shop=shop,
                    low=min(series, key=lambda o: o["total"]),
                    last=series[-1],
                    average=round(sum(o["total"] for o in series) / len(series)),
                    days=len(series),
                )
            )
    return dict(
        points=points,
        shops=sorted(shops, key=lambda x: x["low"]["total"]),
        days=days,
        best=min(points, key=lambda x: x["total"], default=None),
    )


def plan(items, offers, limit=2, fee=0, enabled=None):
    enabled = enabled if enabled is not None else list(SHOPS)
    day = today()
    current = [o for o in offers if o["shop"] in enabled and status(o, day) == "current"]
    prepared = []
    for item in items:
        by_shop = {}
        for o in comparison(item, current, day):
            by_shop.setdefault(o["shop"], o)
        prepared.append(list(by_shop.values()))

    plans = []
    for k in range(1, len(enabled) + 1):
        for combo in combinations(enabled, k):
            picks = [next((o for o in options if o["shop"] in combo), None) for options in prepared]
            used = {o["shop"] for o in picks if o}
            if k > 1 and len(used) != k:
                continue
            subtotal = sum(o["total"] for o in picks if o)
            plans.append(
                dict(
                    shops=list(combo),
                    count=sum(o is not None for o in picks),
                    picks=picks,
                    subtotal=subtotal,
                    fee=fee * (k - 1),
                    total=subtotal + fee * (k - 1),
                )
            )
    plans.sort(key=lambda p: (-p["count"], p["total"], len(p["shops"]), p["shops"]))
    chosen = next(p for p in plans if len(p["shops"]) <= limit)
    single = [
        dict(shop=p["shops"][0], count=p["count"], total=p["total"]) for p in plans if len(p["shops"]) == 1
    ]
    baseline = single[0] if single[0]["count"] == len(items) and items else None
    rows = []
    for item, pick, options in zip(items, chosen["picks"], prepared):
        row = dict(**item, best=pick, alternatives=options, past=None)
        if not pick and not options:
            row["past"] = history(item, (o for o in offers if o["shop"] in enabled), 365)["best"]
        rows.append(row)
    return dict(
        rows=rows,
        count=chosen["count"],
        subtotal=chosen["subtotal"],
        total=chosen["total"],
        fee=chosen["fee"],
        saved=baseline["total"] - chosen["total"] if baseline else None,
        baseline=baseline,
        singles=single,
        limit=limit,
        groups=[
            dict(
                shop=s,
                count=sum(o is not None and o["shop"] == s for o in chosen["picks"]),
                total=sum(o["total"] for o in chosen["picks"] if o and o["shop"] == s),
            )
            for s in chosen["shops"]
            if chosen["count"]
        ],
    )
