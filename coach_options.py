"""Manual choices, never automatic shopping rules. Keep product and price checks separate."""

import re
from functools import lru_cache

import coach_products
import household
import prices

# Only explicit brands in the relevant retailer's catalogue. A generic quality
# label (e.g. Bio or IP-Suisse) or a retailer stocking a brand is not evidence.
_BRANDS = {
    "aldi": (
        "Milsani",
        "Milfina",
        "Saveurs Suisses",
        "Nature Suisse",
        "All Seasons",
        "Le Gusto",
        "King’s Crown",
        "Happy Harvest",
        "Back Family",
        "Kokett",
        "Lacura",
        "Mamia",
        "Tandil",
        "Power Force",
        "Choceur",
        "Karlskrone",
        "Almare Seafood",
        "Golden Seafood",
        "My Vay",
        "Gourmet Finest Cuisine",
        "Good Choice",
        "Bio Natura",
        "Panetteria",
        "Rio d’Oro",
        "Westcliff",
        "Barissimo",
        "Snack Fun",
        "Grandessa",
        "Cucina",
        "Arlberger",
        "Ombia",
        "Gut Bio",
    ),
    "lidl": (
        "Milbona",
        "Freshona",
        "Solevita",
        "Lupilu",
        "Cien",
        "W5",
        "Freeway",
        "Alesto",
        "Chef Select",
        "Sondey",
        "Vemondo",
        "Deluxe",
        "Qualité Suisse",
        "Combino",
        "Maribel",
        "Formil",
        "Saskia",
        "Silvercrest",
        "Crownfield",
        "Bellarom",
        "Fin Carré",
    ),
    "coop": (
        "Prix Garantie",
        "Qualité & Prix",
        "Naturaplan",
        "Naturafarm",
        "Oecoplan",
        "Fine Food",
        "Betty Bossi",
        "Primagusto",
        "JaMaDu",
        "Coop Bio",
        "Coop Free From",
    ),
    "migros": (
        "M-Budget",
        "M-Classic",
        "Migros Bio",
        "Migros Daily",
        "Migros Sélection",
        "Sélection",
        "Anna’s Best",
        "Valflora",
        "Condy",
        "Frey",
        "M-Plus",
        "Midor",
    ),
    "denner": ("Denner Primess", "Denner Bio", "Denner", "Mmmh"),
    "ottos": ("OTTO’S",),
}


def _brand_key(text):
    return prices.norm(text.replace("’", "'"))


_BRAND_INDEX = {shop: {_brand_key(brand): brand for brand in names} for shop, names in _BRANDS.items()}


@lru_cache(maxsize=20000)
def private_label(shop: str, name: str) -> str | None:
    """Return the display label, never infer a private label from price or shop alone."""
    shop = prices.norm(shop).replace(" ", "")
    title = _brand_key(name)
    title = re.sub(r"\bm(budget|classic)\b", r"m \1", title)
    title = re.sub(r"\bottos\b", "otto s", title)
    title = re.sub(r"\bqualite (?:und|et) prix\b", "qualite prix", title)
    return next(
        (brand for key, brand in _BRAND_INDEX.get(shop, {}).items() if f" {key} " in f" {title} "),
        None,
    )


# Match product nouns at the end of a label. An ingredient or flavour by itself
# must not turn a prepared meal, juice, pet food or confectionery into a match.
_FOOD = {
    "beer": r"(?:lager ?)?bier (?:lager )?alkoholfrei(?: lager)?|alkoholfrei(?:es)? (?:lager ?)?bier",
    "pickles": r"cornichons(?: mini)?",
    "salami": r"salam[ie](?: (?:nostrano|(?:tipo )?milano|citterino))?",
    "iced_tea": r"(?:eistee|ice ?tea)(?: (?:pfirsich|peach|zitrone|lemon|gruntee|classic|minze))*",
    "cola": r"(?:cola|pepsi)(?: original| regular| dosen)?",
    "citrus_soda": r"(?:gazzosa|sinalco|orangina|fanta|oran zitro|orangenlimonade|zitronenlimonade)(?: orange| zitrone| mandarine)?",
    "orange_juice": r"orangen ?saft|saft orange",
    "apple_juice": r"apfel ?saft|saft apfel",
    "lemon_juice": r"zitronen ?saft|saft zitrone",
    "mayonnaise": r"(?:mayo|mayonnaise)(?: duo| classique| classic| francaise| franzosische art)?",
    "ketchup": r"(?:tomaten ?)?ketchup(?: classic)?",
    "chopped_tomatoes": r"(?:(?:gehackte|geh) tomaten|tomaten (?:geh|gehackt|bio gehackt))(?: nature)?",
    "sweetcorn": r"(?:zucker ?)?mais (?:dose|in der dose)|zucker ?mais|dosenmais|sonnenmais",
    "pineapple": r"ananas (?:in scheiben|scheiben|in eigenem saft)",
    "breadcrumbs": r"paniermehl|semmelbrosel",
    "puff_pastry": r"blatterteig(?: classic| rund| rechteckig| ausgewallt)?",
    "bagel": r"bagels?(?: nature| plain)?",
    "bread_roll": r"mehrkorn ?brotchen|mehrkorn ?brotli",
    "farm_bread": r"(?:buure|bauern) ?brot",
    "yeast": r"hefe|frischhefe|frische hefe",
    "small_tomatoes": r"(?:dattel|cherry|cocktail) ?tomaten",
    "kiwi": r"kiwis?(?: gold| grun| green)?",
    "persimmon": r"kakis?(?: per stuck)?|persimonen?|sharonfrucht",
    "cream_cheese": r"frischkase(?: natur| nature| classic| original)?",
    "cottage_cheese": r"(?:huttenkase|cott(?:age)? ch(?:eese)?)(?: natur| nature)?",
    "herb_butter": r"krauter ?butter",
    "sour_cream": r"sau(?:er|rer) halbrahm|halbrahm sauer",
    "spray_cream": r"dosenrahm|spruhrahm",
    "grated_gruyere": r"gruyere (?:aop )?(?:ger|gerieben)|geriebener gruyere(?: aop)?",
    "cream_cheese_slices": r"rahmk(?:ase)? ?schei(?:ben)?",
    "fondue": r"fondue moitie (?:m|moitie)",
    "wiener": r"wienerli|wiener wurstchen",
    "sausage": r"schubli[g]?",
    "cipollata": r"cipollata[s]?",
    "grill_sausage": r"grillw(?:urst|urste)?",
    "cured_sticks": r"bergluftstangen(?: mild)?",
    "ham": r"(?:bauern ?)?saftschinken|kochschinken|hinterschinken(?: gekocht)?",
    "bacon": r"(?:brat|fruhstucks|bauern) ?speck|speck geschnitten",
    "bacon_cubes": r"speck ?wu(?:r|ir)fel",
    "mixed_mince": r"hackfl(?:eisch)? gemischt|gemischtes hackfleisch",
    "smoked_salmon": r"rae?ucher ?lachs|lachs gerauchert|geraucherter lachs",
    "chips": r"pommes(?: fr| frites)?|wellenschnittpommes|ofenpommes",
    "creamed_spinach": r"rahm ?spinat|spinat mit rahm",
}
# Require frozen provenance for products also sold as fresh produce.
_FROZEN = {
    "mixed_veg": r"(?:(?:herbst|kaiser|wok|pfannen) ?gemuse|gemuse ?(?:misch(?:ung)?|mix)|gem (?:misch|mix))(?: mediterran| italienische art| asiatische art)?",
    "peas": r"(?:garten)?erbsen",
    "beans": r"grune bohnen|bohnen grun|buschbohnen",
    "broccoli": r"bro(?:cc|kk)oli(?: ?roschen)?",
    "cauliflower": r"blumenkohl(?: ?roschen)?",
    "sprouts": r"rosenkohl",
    "leaf_spinach": r"blattspinat(?: ungewurzt)?",
    "chopped_spinach": r"hackspinat(?: ungewurzt)?",
    "raspberries": r"himbeeren",
    "blueberries": r"heidelbeeren|blaubeeren",
    "strawberries": r"erdbeeren",
    "mixed_berries": r"(?:wald)?beeren(?: ?mix| ?mischung)?",
}
_CARE = {
    "shower": r"duschgel|duschcreme|cremedusche|pflege dusche",
    "shampoo": r"(?:familien)?shampoo",
    "liquid_soap": r"flussigseife|handseife flussig",
    "toothpaste": r"zahnpasta|zahncreme",
    "shave_gel": r"rasiergel",
    "shave_foam": r"rasierschaum",
    "roll_on": r"deo roll on|deoroller",
    "dish_soap": r"(?:hand)?spulmittel|handabwaschmittel",
    "diapers": r"windeln?",
    "paper": r"toilettenpapier|to ?pa",
    "kitchen_roll": r"kuchenrollen?|kuchenpapier",
    "foil": r"alu(?:minium)? ?folie",
}
_FOOD_MATCH = re.compile(
    r"\b(?:" + "|".join(f"(?P<{key}>{expr})" for key, expr in {**_FOOD, **_FROZEN}.items()) + r")$"
)
_CARE_MATCH = re.compile(r"\b(?:" + "|".join(f"(?P<{k}>{v})" for k, v in _CARE.items()) + r")\b")
_LIQUID = {"beer", "iced_tea", "cola", "citrus_soda", "orange_juice", "apple_juice", "lemon_juice"}
_COUNT = {"paper", "diapers", "kitchen_roll", "foil"}
_PRODUCE = {"kiwi", "persimmon", "small_tomatoes"}

_SPECIAL = re.compile(
    r"gluten|laktose|lactose|allerg|free from|\baha\b|vegan|vegetari|pflanzlich|"
    r"halal|koscher|protein|sensitiv|parfumfrei|duft(?:stoff)?frei|kinder|junior|medizin|"
    r"ohne (?:duft|parfum|farbstoff)|frei von|hypoallergen|feuchttuch|"
    r"eingelegt|scharf|chili|honig|senf|paprika|pfeffer|knoblauch|truffel|nuss|mandel|"
    r"wild|rind|schwein|geflue?gel|poulet|truten|pizza|snack|sauce|sandwich|chips|salat|"
    r"panache|radler|sirup|syrup|nektar|konzentrat|smoothie|booster|energy|koffeinfrei|"
    r"baguette|bratwurst|pesto|\bpasta|nudel|ravioli|suppe|bouillon|creme fraiche|quark|joghurt|"
    r"dessert|riegel|bonbon|gummi|glace|schoko|kuchen\b|keks|fruchtgummi|futter|tierbedarf|"
    r"feucht(?:es|e|en)?\b|schuppen|spulung|aufhell|zahnfleisch|prothese|bleich|"
    r"nachfull|trockenshampoo|trocken shampoo|pants|hosenwindel|dusch shampoo|"
    r"suss ?kartoffel|suess ?kartoffel|sweet potato|getrocknet|bratensosse|babynahrung|"
    r"mariniert|\bgewurzt|dressing|schorle|haribo|aroma cola|getrankepulver"
)
_SUGAR = re.compile(r"\b(?:zero|zuckerfrei|ohne zucker|light|z)\b")
_LABEL = re.compile(r"\b(?:demeter|knospe|import|fairtrade|vollkorn|dinkel|butter|recycling)\b")
_ORGANIC = re.compile(r"\b(?:bio|biosuisse|demeter|organic|naturaplan|knospe)\b")
_SWISS = re.compile(r"\b(?:schweizer\w*|schweiz|swiss|suisse|ch)\b")
_COLD = re.compile(r"\b(?:all seasons|findus|t ?k|tief ?(?:ge)?kue?hl\w*|(?:tief)?gefroren\w*|frozen)\b")


@lru_cache(maxsize=20000)
def _type(name):
    title = coach_products._purchase_name(name).replace("cott ch", "cottage cheese")
    if _SPECIAL.search(title):
        return None
    frozen = bool(_COLD.search(title))
    text = _COLD.sub("", title).strip()
    sugar = "light" if re.search(r"\blight\b", text) else "zero" if _SUGAR.search(text) else None
    text = " ".join(_SUGAR.sub("", text).split())
    care = _CARE_MATCH.search(text)
    match = care or _FOOD_MATCH.search(text)
    if not match:
        return None
    kind = match.lastgroup
    if kind in _FROZEN and not frozen:
        return None
    if kind in {*_FROZEN, "sweetcorn", "chips", "creamed_spinach"} and re.search(
        r"\b(?:frisch\w*|roh|kolben)\b", title
    ):
        return None
    if frozen and kind not in _FROZEN and kind not in {"chips", "creamed_spinach", "mixed_mince"}:
        return None
    if sugar and kind not in {"cola", "iced_tea", "citrus_soda", "ketchup"}:
        return None
    if not care and re.search(
        r"\d|\bohne\b|\bmit\b|zucker|fett|\b(?:mix|krauter)\b", text[: match.start()]
    ):
        return None
    if kind in {"beer", "salami", "pickles"} and re.search(r"gerauchert|krauter|mix", text):
        return None
    if care and (len(_CARE_MATCH.findall(text)) != 1 or (kind == "toothpaste" and "weiss" in text)):
        return None

    # A declared requirement must survive the substitution. Never infer a
    # diaper size, roll count, or foil length from price or the retail unit.
    measure = None
    if kind == "diapers":
        size = re.search(r"\b(?:grosse|gr|windeln?)\s*([1-8])\b", text)
        if not size or "+" in name:
            return None
        measure = size[1]
    elif kind == "foil":
        length = re.search(r"\b(\d+)\s*m\b", text)
        if not length:
            return None
        measure = length[1]
    elif kind in {"paper", "kitchen_roll"}:
        layers = re.search(r"\b(\d)\s*lagig\b", text)
        measure = layers[1] if layers else None
    elif care:
        combo = re.search(r"\b(\d+) in 1\b", text)
        measure = combo[1] if combo else None
    return (
        kind,
        bool(_ORGANIC.search(title)),
        bool(_SWISS.search(title)),
        frozenset(_LABEL.findall(title)),
        sugar,
        measure,
        frozen if kind == "mixed_mince" else False,
    )


def group(name: str) -> str | None:
    """Index possible swaps. A common key alone does not establish suitability."""
    features = _type(name)
    return features[0] if features else None


_CAUTION = {
    "beer": "Andere Biersorte. Auf «alkoholfrei» achten und Gebindegrösse prüfen.",
    "pickles": "Sud und Abtropfgewicht beider Gläser prüfen.",
    "salami": "Andere Salamisorte. Fleischart, Zutaten und Geschmack prüfen.",
    "sweetcorn": "Nur Konserven vergleichen. Abtropfgewicht und Salzzusatz prüfen.",
    "pineapple": "Abtropfgewicht und Zuckerzusatz beider Dosen prüfen.",
    "chopped_tomatoes": "Tomatenanteil, Würzung und Saftanteil prüfen.",
    "mixed_veg": "Gemüsesorten, Anteile und Würzung der Tiefkühlmischung prüfen.",
    "chips": "Schnitt, Würzung und Eignung für Ofen oder Fritteuse prüfen.",
    "creamed_spinach": "Rahmanteil, Würzung und Lagerung prüfen.",
    "kiwi": "Sorte, Reifegrad und Fruchtgrösse prüfen.",
    "persimmon": "Sorte und Reifegrad prüfen.",
    "small_tomatoes": "Tomatensorte, Grösse und Geschmack prüfen.",
    "paper": "Rollenanzahl, Lagen und Blattzahl pro Rolle prüfen.",
    "kitchen_roll": "Lagen, Blattzahl und Grösse pro Rolle prüfen.",
    "diapers": "Gewichtsbereich, Passform und Saugstärke prüfen.",
    "foil": "Breite und Stärke der gleich langen Folien prüfen.",
    "toothpaste": "Fluoridgehalt und Eignung für die eigene Zahnpflege prüfen.",
}


def review(row: dict, product: dict, context: household.Context) -> str | None:
    """Check contents only, independently of shop, cost, availability or pack arithmetic."""
    a, b = row["name"], product["name"]
    kind = group(a)
    if not kind or _type(a) != _type(b) or context.blocked(a) or context.blocked(b):
        return None
    if coach_products._purchase_name(a) == coach_products._purchase_name(b):
        return None
    for item in (row, product):
        note = prices.norm(item.get("delivery_note") or "")
        if (
            coach_products._FROZEN.search(note)
            and kind not in _FROZEN
            and kind not in {"chips", "creamed_spinach"}
        ):
            return None
    if kind in _CAUTION:
        return _CAUTION[kind]
    if kind in _FROZEN:
        return "Nur Tiefkühlware vergleichen. Zusätze, Schnitt und Zubereitung prüfen."
    if kind in _LIQUID:
        return "Geschmacksrichtung, Fruchtanteil und Zucker- oder Süssstoffgehalt prüfen."
    if kind in _CARE:
        return "Zusammensetzung, Duftstoffe und Verträglichkeit prüfen."
    if kind in {
        "wiener",
        "sausage",
        "cipollata",
        "ham",
        "bacon",
        "bacon_cubes",
        "mixed_mince",
        "grill_sausage",
        "cured_sticks",
    }:
        return "Fleischart, Fettanteil und Verarbeitung prüfen."
    if kind == "smoked_salmon":
        return "Herkunft, Schnitt und Räucherverfahren prüfen."
    return "Rezeptur, Zutaten und Verwendungszweck auf beiden Packungen prüfen."


def amount(item: dict, kind: str) -> float:
    """Return grams, millilitres or a trustworthy count. Compare only within a shared base."""
    if kind not in _FOOD and kind not in _FROZEN and kind not in _CARE:
        return 0
    base, scale = prices.UNITS.get(item["unit"], (None, 0))
    if kind in _PRODUCE and base == "Stk":
        if not float(item["quantity"]).is_integer():
            return 0
    elif kind in _COUNT:
        if base != "Stk" or not float(item["quantity"]).is_integer():
            return 0
        if kind != "foil" and item["quantity"] <= 1:
            return 0
    elif kind in _LIQUID or kind in _CARE:
        if base != "l":
            return 0
    elif base != "kg" and not (kind in {"ketchup", "mayonnaise", "spray_cream"} and base == "l"):
        return 0
    return round(item["quantity"] * scale, 6)


def candidate(row: dict, catalogue: list[dict], context: household.Context) -> dict | None:
    """Compare whole packs, retaining only a cheaper option that the user can verify."""
    kind = group(row["name"])
    if not kind or row.get("source") != "receipt" or context.blocked(row["name"]):
        return None
    need = amount(row, kind)
    if need <= 0 or (kind == "beer" and need % 500):
        return None

    # A newer price or condition supersedes yesterday's quote, even if it costs more.
    latest = {}
    for product in catalogue:
        if product["shop"] != row["shop"] or product["source"] != "web" or not product.get("id"):
            continue
        url = product.get("url")
        if not url or not url.startswith("https://") or group(product["name"]) != kind:
            continue
        previous = latest.get(url)
        if not previous or (product["observed"], product["id"]) > (previous["observed"], previous["id"]):
            latest[url] = product

    day = prices.today()
    options = []
    for product in latest.values():
        if prices.status(product, day) != "current" or product["observed"] > day.isoformat():
            continue
        caution = review(row, product, context)
        if not caution:
            continue
        size = amount(product, kind)
        if size <= 0 or prices.UNITS[row["unit"]][0] != prices.UNITS[product["unit"]][0]:
            continue
        if kind == "beer" and size != 500:
            continue
        quote = prices.price_for(row, product)
        if not quote or not 0 < quote["total"] < row["cents"]:
            continue
        if product.get("max_packs") is not None and quote["packs"] > product["max_packs"]:
            continue
        extra = round(quote["packs"] * size - need, 6)
        if not 0 <= extra <= need:
            continue
        if kind == "beer":
            caution += " 500 ml pro Flasche oder Dose."
        if extra:
            unit = {"kg": "g", "l": "ml", "Stk": "Stk."}[quote["base"]]
            caution += f" Laut Packungsangabe {extra:g} {unit} mehr."
        options.append(dict(quote, saving=row["cents"] - quote["total"], caution=caution))
    return min(options, key=lambda o: (o["total"], o["per"], o["name"], o["id"]), default=None)
