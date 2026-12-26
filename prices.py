"""Compare whole purchasable packs in integer centimes. Never impute a missing price."""

import re
import unicodedata
from collections import defaultdict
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
    words = " ".join(re.findall("[a-z0-9]+", s))
    return re.sub(r"\b(?:wc ?papier|klopapier)\b", "toilettenpapier", words)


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
    "heidelbeeren": ["heidelbeeren", "heidelbeere", "blaubeeren", "blaubeere"],
    "himbeeren": ["himbeeren", "himbeere"],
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
    "rahm": ["rahm", "vollrahm", "halbrahm"],
    "salz": ["salz", "meersalz", "kochsalz", "speisesalz"],
    "kase": ["kase", "gruyere", "emmentaler", "gouda", "appenzeller", "tilsiter"],
    "mozzarella": ["mozzarella", "mozzarelline"],
    "lachs": [
        "lachs",
        "lachsfilet",
        "lachsfilets",
        "lachsruckenfilet",
        "wildlachsfilets",
        "wildlachsfilet",
        "wildlachs",
    ],
    "broccoli": ["broccoli", "brokkoli"],
}
REVERSE = {k: v for v, a in GROUPS.items() for k in a}
NOT_FOOD = set(
    "tierbedarf nassfutter katzenfutter hundefutter leckerlis purina kuchenteig brotfertigmischung reibkasemischung ravioli saft smoothie chips sauce pizza glace suppe salat getrank kuchen schokolade purée puree bonbons eis schoko quetschie nektar riegel pulver dessert musli torte keks schoggi drink sirup konfiture brotaufstrich brei gewurz pesto gehackt getrocknet gefroren getrocknete getrockneter tiefgekuhlt fruchtsnack farmatura gerichte gehackte geraffelt streichcreme fladenbrot fruchtgummi schokoladen tagliatelle uberraschungs sonnenpflege body pflege lsf kosmetik lotion krautspezialitaten rotkraut".split()
)
FRESH = {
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
    "himbeeren",
    "broccoli",
    "peperoni",
    "knoblauch",
    "ananas",
}
FRUIT_EXCLUDE = set(
    "seeds saatgut samen thunfisch salami gefullt limette auflauf kartoffeltaschen "
    "proteinjoghurt proteinjogurt fruchtjoghurt milk joghurtalternative yoghurt milch limonade soda fanta panache brausetabletten waschmittel spulmittel shampoo duschgel kase bratwurst antipasti baguette brot gegrillt pasta lachsseite "
    "chirat joffy hugo party pops scheiben rondellen koscher blévita blevita hundesnack kuchenstuck rortli vide dampf gedampft flips dar vida mineralwasser wasser volvic milchbrei fruchtschnitten monaten monat jahren babybio hipp quetschbeutel cracker joghurt jogurt quark fruchtequark fruchtriegel fruchtchips zauberriegel gerieben gemusebanane platanos gummis mit stange sauer essig gewurzgurken essiggurken fix selber knusper rohschinken sauce frittes flocken nesseln apfelmark pommes wedges stock rosti gnocchi gratin salzig puree gewurz frier panade".split()
)
_MEAT_FLAVOUR = {"instant", "nudeln", "noodles", "bouillon", "bruhen", "bruhe", "gewurzmischungen"}
PAIR_EXCLUDE = {
    "pouletbrust": "hauchdunn smoky aufschnitt hauchfein curry braten gerauchert charcuterie".split(),
    "linsen": "burger spaghetti penne fusilli nudeln dahl dal pasta mit eintopf crackers sticks".split(),
    "toilettenpapier": "feucht feuchtes feuchte feuchtem tucher feuchttucher".split(),
    "gruyere": "schmelzkase schmelzkasescheiben schmelzkasezubereitung fondue kasegeback sandwich".split(),
    "lachs": "blatterteig onigiri sushi sashimi tataki forelle vegan vegane veganer alternative crevettenspiess graved gebeizt gerauchert spinat pastete canape pflanzenbasis".split(),
    "butter": "sel joghurt chicken mit mehl rama laugenspitz brezel laugenbrezel erdnuss peanut gesalzen krauter truffel croissant gipfel zopf mandel bretzel vegan pflanzlich".split(),
    "milch": "ziegen hafer soja vegan mandel schokoladen kaffee kondens kakao latte yoghurt joghurt drinkpulver".split(),
    "eier": "picnic gekocht gekochte gefarbt pic nic picknick surprise teigwaren spaghetti".split(),
    "joghurt": "dressing sauce".split(),
    "kaffee": "kapseln getrank kapsel".split(),
    "tomaten": "passiert geschalt pelati tomatenmark passierte geschalte gewurfelt dosen".split(),
    "zucker": ["vanillin", "vanille", "ohne", "weniger", "zuckerzusatz"],
    "salz": [
        "ohne",
        "weniger",
        "snack",
        "popcorn",
        "kartoffelsticks",
        "karamell",
        "peanuts",
        "nuts",
        "flips",
        "waffeln",
        "schokolade",
        "geback",
        "schinken",
        "oliven",
        "linsen",
        "mit",
    ],
    "knoblauch": [
        "sardellenfilets",
        "raclettescheiben",
        "gewurzspezialitat",
        "oliven",
        "feinkostsauce",
        "gusto",
    ],
    "rahm": ["saurer", "sauer", "saucen", "kugeln", "saucenpulver", "ersatz", "spruhrahm"],
    "kase": [
        "snack",
        "sticks",
        "sandwich",
        "blatterteig",
        "bratwurst",
        "platzli",
        "vollmilch",
        "antipasti",
        "biber",
    ],
    "schinken": ["sandwich", "blatterteig", "baguette"],
    "schokolade": ["dessertcreme", "muesli", "dreikonigskuchen", "waffeln"],
    "huhn": _MEAT_FLAVOUR,
    "fleisch": _MEAT_FLAVOUR,
    "poulet": _MEAT_FLAVOUR,
    "salat": ["ei", "eier"],
    "bohnen": ["kaffee"],
    "peperoni": ["oliven", "nussmischung", "nuts", "kartoffelsticks", "linsenwaffel", "edelsuss", "gemahlen"],
    "orangen": ["cox", "ruebli", "rubli"],
    "broccoli": ["potato", "snack"],
    "spargel": ["broccoli", "bimi"],
    "mehl": ["mit", "teig"],
    "ruebli": ["mit", "erbsen"],
    "mozzarella": ["mit", "pizza", "tomaten", "sticks", "paniert"],
    "apfel": "essig zimt mus schorle".split(),
}


_GROUND = {"gemahlener", "gemahlene", "gemahlenes", "gemahlenen"}
_BEANS = {"kaffeebohnen", "bohnenkaffee"}
_NATURAL = {"naturjoghurt", "naturejoghurt", "naturjogurt", "naturejogurt"}
_DISHPREFIX = {"geschirrspul", "geschirrspuler", "spulmaschinen"}
# Specific Swiss dishwasher product lines omit the appliance from the title.
# Never infer this from "Tabs" alone (e.g. Javel, denture or machine cleaners).
_DISH_TABS = re.compile(
    r"(?:m budget|handymatic(?: classic| supreme)?|nature clean) "
    r"(?:all in one (?:ultra )?|classic )tabs(?: lemon| vegan)?"
)


@lru_cache(maxsize=20000)
def _words(name):
    """Shared vocabulary for the index, literal matching and explicit AI constraints."""
    text = norm(name)
    words = set(text.split())
    if words & _GROUND:
        words.difference_update(_GROUND)
        words.add("gemahlen")
    if words & _BEANS:
        words.difference_update(_BEANS)
        words.add("kaffee")
        # "Kaffeebohnen gemahlen" is ground coffee, not a bag of whole beans.
        if "gemahlen" not in words:
            words.add("bohnen")
    if words & _NATURAL:
        words.difference_update(_NATURAL)
        words.update(("joghurt", "nature"))
    if "natur" in words and words.intersection(GROUPS["joghurt"]):
        words.remove("natur")
        words.add("nature")
    if "tabs" in words and words & _DISHPREFIX:
        words.difference_update(_DISHPREFIX)
        words.remove("tabs")
        words.add("geschirrspultabs")
    if "spulmaschinentabs" in words:
        words.remove("spulmaschinentabs")
        words.add("geschirrspultabs")
    if "tabs" in words and _DISH_TABS.fullmatch(text):
        words.add("geschirrspultabs")
    return frozenset(words)


@lru_cache(maxsize=20000)
def _terms(name):
    """Group aliases for candidate selection. Full matching still checks each variant."""
    return frozenset(REVERSE.get(word, word) for word in _words(name))


@lru_cache(maxsize=20000)
def matches(query, name):
    q, n = norm(query), norm(name)
    if not q or not n:
        return False
    if q == n:
        return True
    if not _terms(query).issubset(_terms(name)):
        return False
    if not compatible(query, name):
        return False
    words = _words(name)
    for key in _words(query):
        group = REVERSE.get(key, key)
        if key in words:
            continue
        if key != group and group in (
            "milch",
            "pasta",
            "mehl",
            "brot",
            "kaffee",
            "reis",
            "kase",
            "butter",
            "rahm",
            "salz",
        ):
            return False
        if not words.intersection(GROUPS.get(group, [])):
            return False
    return True


@lru_cache(maxsize=20000)
def compatible(query, name):
    """Hard product exclusions, shared with non-literal retrieval."""
    words = _words(name)
    requested = _words(query)
    # In Swiss catalogues bare "Paprika" frequently describes a spice or flavour.
    if (
        "peperoni" in requested
        and "paprika" in words
        and "peperoni" not in words
        and not words.intersection({"frisch", "rot", "rote", "gelb", "gelbe", "grun", "grune", "gemischt"})
    ):
        return False
    if (words & NOT_FOOD) - requested:
        if not ("milch" in requested and words & NOT_FOOD == {"drink"}):
            return False
    if any(REVERSE.get(k, k) in FRESH for k in requested) and words.intersection(FRUIT_EXCLUDE) - requested:
        return False
    for key in requested:
        group = REVERSE.get(key, key)
        if (words & set(PAIR_EXCLUDE.get(key, PAIR_EXCLUDE.get(group, [])))) - requested:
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


@lru_cache(maxsize=4096)
def _pack_totals(required, pack_size, cents, base):
    # Numeric inputs only. Equal price/pack combinations recur on many days in history.
    packs = max(1, ceil(round(required / pack_size, 9)))
    return packs, packs * cents, round(cents * (1 if base == "Stk" else 1000) / pack_size)


def price_for(item, o):
    if item["unit"] not in UNITS:
        return None
    need, factor = UNITS[item["unit"]]
    base, size = UNITS[o["unit"]]
    if (
        need == "Stk"
        and item["quantity"] > 1
        and _terms(item["name"]).intersection({"toilettenpapier", "geschirrspultabs"})
        and (base != "Stk" or (o["quantity"] == 1 and o["source"] == "web"))
    ):
        return None
    # A fruit name on a drinks label does not satisfy a request for whole fruit.
    if (
        need == "Stk"
        and base == "l"
        and _terms(item["name"]) <= FRESH | {"bio", "frisch"}
        and _terms(item["name"]) & FRESH
    ):
        return None
    pack_size = o["quantity"] * size
    if need == base:
        packs, total, per = _pack_totals(item["quantity"] * factor, pack_size, o["cents"], base)
    # Stk denotes complete retail packs for non-countable products.
    elif need == "Stk" and "eier" not in _terms(item["name"]):
        packs = max(1, ceil(item["quantity"]))
        total, per = packs * o["cents"], round(o["cents"] * 1000 / pack_size)
    else:
        return None
    return {
        **o,
        "packs": packs,
        "total": total,
        "base": base,
        "per": per,
    }


def comparison(item, offers, day=None, *, matcher=None, suggestions=False):
    day = day or today()
    candidates = []
    for o in offers:
        evidence = {}
        if matcher:
            evidence = matcher.check(item["name"], o)
            if not evidence or (not suggestions and evidence["confidence"] == "prüfen"):
                continue
        elif not matches(item["name"], o["name"]):
            continue
        choice = price_for(item, o)
        if choice:
            choice.update(evidence)
            choice["status"] = status(o, day)
            candidates.append(choice)
    if matcher:
        from matching import annotate

        annotate(candidates, matcher.context.profile.max_premium, item)
    else:
        candidates.sort(key=lambda x: (x["total"], x["per"], x["shop"], x["name"]))
    return candidates


def history(item, offers, days=90):
    day = today()
    start = (day - timedelta(days=days - 1)).isoformat()
    by_day = {}
    for o in offers:
        if o["observed"] < start or o["condition"] or not matches(item["name"], o["name"]):
            continue
        priced = price_for(item, o)
        if not priced:
            continue
        key = (o["observed"], o["shop"])
        rank = (priced["total"], priced["per"], o["shop"], o["name"])
        if key in by_day and rank >= by_day[key][0]:
            continue
        priced["status"] = status(o, day)
        if priced["status"] != "future":
            by_day[key] = (rank, priced)
    # Sort the daily winners, preserving the same tie order as comparison().
    points = [row for _, row in sorted(by_day.values(), key=lambda p: (p[1]["observed"], p[0]))]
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


def plan(items, offers, limit=2, fee=0, enabled=None, *, matcher=None):
    enabled = enabled if enabled is not None else list(SHOPS)
    day = today()
    # Index only requested terms, once per request. No shop data survives a write or date change.
    requested = {term for item in items for term in _terms(item["name"])}
    index = defaultdict(list)
    extra_names = defaultdict(list)
    if matcher:
        for item in items:
            for name in matcher.extras(item["name"]):
                extra_names[name]
    for o in offers:
        if o["shop"] in enabled:
            if o["name"] in extra_names:
                extra_names[o["name"]].append(o)
            for term in requested.intersection(_terms(o["name"])):
                index[term].append(o)
    prepared = []
    economic = []
    past = []
    cutoff = (day - timedelta(days=364)).isoformat()
    for item in items:
        # A match must contain every requested term, so the smallest bucket suffices.
        candidates = min((index[t] for t in _terms(item["name"])), key=len, default=())
        if matcher:
            other = (o for name in matcher.extras(item["name"]) for o in extra_names[name])
            candidates = list({id(o): o for o in (*candidates, *other)}.values())
        ranked = comparison(item, candidates, day, matcher=matcher)
        by_shop = {}
        for o in ranked:
            if o["status"] == "current":
                by_shop.setdefault(o["shop"], o)
        prepared.append(list(by_shop.values()))
        economic.append(
            sorted(
                (o for o in ranked if o["status"] == "current"),
                key=lambda o: (o["total"], o["per"], o["shop"], o["name"]),
            )
        )
        past.append(
            None
            if by_shop
            else min(
                (
                    o
                    for o in ranked
                    if o["observed"] >= cutoff
                    and not o["condition"]
                    and o["status"] in ("expired", "receipt")
                ),
                key=lambda o: (o["total"], o["observed"]),
                default=None,
            )
        )

    has_preferences = bool(matcher and any(o["preference"] for opts in prepared for o in opts))
    ceiling = matcher.context.profile.max_premium if matcher else 0
    plans = []
    for k in range(1, min(limit, len(enabled)) + 1):
        for combo in combinations(enabled, k):
            for source in [prepared, economic] if has_preferences else [prepared]:
                picks = [next((o for o in options if o["shop"] in combo), None) for options in source]
                used = {o["shop"] for o in picks if o}
                if k > 1 and len(used) != k:
                    continue
                subtotal = sum(o["total"] for o in picks if o)
                plans.append(
                    dict(
                        shops=list(combo),
                        count=sum(o is not None for o in picks),
                        picks=picks,
                        affinity=sum(
                            o.get("preference", 0) for o in picks if o and o.get("match") != "Sparregel"
                        ),
                        swaps=sum(1 for o in picks if o and o.get("match") == "Sparregel"),
                        subtotal=subtotal,
                        fee=fee * (k - 1),
                        total=subtotal + fee * (k - 1),
                    )
                )
    plans.sort(key=lambda p: (-p["count"], p["total"], len(p["shops"]), p["shops"]))
    cheapest = plans[0]
    # Household choices may improve the fit within the household ceiling over the best complete route,
    # including travel costs. Within an equal fit always take the cheaper route.
    chosen = max(
        (
            p
            for p in plans
            if p["count"] == cheapest["count"] and p["total"] * 100 <= cheapest["total"] * (100 + ceiling)
        ),
        key=lambda p: (p["affinity"], -p["total"], p["swaps"]),
    )
    single = {}
    for p in plans:
        if len(p["shops"]) == 1:
            shop = p["shops"][0]
            single.setdefault(shop, dict(shop=shop, count=p["count"], total=p["total"]))
    single = list(single.values())
    baseline = single[0] if single[0]["count"] == len(items) and items else None
    rows = [
        dict(**item, best=pick, alternatives=options, past=previous)
        for item, pick, options, previous in zip(items, chosen["picks"], prepared, past)
    ]
    return dict(
        rows=rows,
        count=chosen["count"],
        subtotal=chosen["subtotal"],
        lowest=cheapest["total"],
        premium=chosen["total"] - cheapest["total"],
        total=chosen["total"],
        fee=chosen["fee"],
        saved=max(0, baseline["total"] - chosen["total"]) if baseline else None,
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
