"""Conservative receipt alternatives. Categories group expenditure, never establish equivalence."""

import re
from functools import lru_cache

import household
import prices

CATEGORIES = {
    "produce": "Früchte & Gemüse",
    "dairy": "Milch, Käse & Eier",
    "meat": "Fleisch & Fisch",
    "staples": "Brot & Vorrat",
    "treats": "Snacks & Süsses",
    "drinks": "Getränke",
    "household": "Haushalt & Pflege",
    "other": "Sonstiges",
}

# Use whole words from the shop or receipt. Broad descriptions such as
# "Fleisch", "Käse", "Snacks" or "Waschmittel" get a spending category only.
_FAMILIES = {
    "produce": {
        "Bananen": "Banane",
        "Äpfel": "Apfel Aepfel",
        "Birnen": "Birne",
        "Rüebli": "Ruebli Rübli Karotte Karotten Möhren Möhre",
        "Tomaten": "Tomate Rispentomaten Cherrytomaten Fleischtomaten",
        "Gurken": "Gurke Salatgurke Salatgurken",
        "Kartoffeln": "Kartoffel Erdäpfel",
        "Zwiebeln": "Zwiebel",
        "Zucchetti": "Zucchini",
        "Broccoli": "Brokkoli",
        "Peperoni": "",
        "Orangen": "Orange",
        "Zitronen": "Zitrone",
        "Avocados": "Avocado",
        "Erdbeeren": "Erdbeere",
        "Heidelbeeren": "Blaubeeren",
        "Trauben": "Tafeltrauben",
        "Blumenkohl": "",
        "Knoblauch": "",
        "Lauch": "",
        "Champignons": "",
    },
    "dairy": {
        "Milch": "Trinkmilch",
        "Vollmilch": "",
        "Magermilch": "",
        "Milchdrink": "Drinkmilch",
        "Eier": "Ei Freilandeier Bodenhaltungseier Frischeier",
        "Butter": "Vorzugsbutter Kochbutter Tafelbutter Markenbutter",
        "Mozzarella": "Mozzarelline",
        "Gruyère": "",
        "Emmentaler": "",
        "Gouda": "",
        "Joghurt Nature": "Joghurt Jogurt Yoghurt Yogurt Naturejoghurt",
        "Vollrahm": "",
        "Halbrahm": "",
        "Magerquark": "",
    },
    "meat": {
        "Pouletbrust": "Pouletbrustfilet Pouletbrustfilets Pouletbrüstchen Hähnchenbrust",
        "Rindshackfleisch": "Rinderhackfleisch Rindshack",
        "Lachs": "Lachsfilet Lachsfilets Lachsrückenfilet",
    },
    "staples": {
        "Brot": "Weissbrot Halbweissbrot Ruchbrot Bauernbrot Vollkornbrot Dinkelbrot Tessinerbrot",
        "Haferflocken": "Haferflöckli",
        "Spaghetti": "Vollkornspaghetti Dinkelspaghetti",
        "Penne": "",
        "Fusilli": "",
        "Reis": "Langkornreis Vollkornreis",
        "Basmatireis": "Basmati",
        "Jasminreis": "",
        "Sushireis": "",
        "Risottoreis": "",
        "Paellareis": "",
        "Mehl": "Weissmehl Weizenmehl",
        "Dinkelmehl": "",
        "Zopfmehl": "",
        "Linsen": "",
        "Passata": "",
        "Rapsöl": "",
        "Olivenöl": "",
        "Sonnenblumenöl": "",
        "Kokosmilch": "Kokosnussmilch",
        "Zucker": "Kristallzucker Feinkristallzucker",
    },
    "drinks": {
        "Kaffee": "",
        "Kaffeebohnen": "Bohnenkaffee",
        "Kaffee gemahlen": "Filterkaffee",
        "Mineralwasser": "",
        "Orangensaft": "",
        "Apfelsaft": "",
    },
    "household": {"Toilettenpapier": "", "Geschirrspültabs": "Spültabs Geschirrspülertabs"},
}
_WORDS = {
    prices.norm(word): label
    for families in _FAMILIES.values()
    for label, aliases in families.items()
    for word in [label, *aliases.split()]
}
_GROUP = {label: key for key, families in _FAMILIES.items() for label in families}

# Secondary categories also cover mixtures, prepared foods and non-comparable goods.
_CATEGORY_HINTS = {
    "household": r"waschmittel|waschpulver|weichspuler|spulmittel|geschirrspul|reiniger|zahn(pasta|creme)|windeln?|shampoo|duschgel|seife|kosmetik|feuchttucher|haushalt|kehricht|kuchenpapier|papierhandtuch|putzmittel",
    "treats": r"schoko|schoggi|chips|snack|guetzli|keks|gummibar|fruchtgummi|bonbon|riegel|waffel|biscuit|popcorn|glace|pralin|nusse|dessert|gipfeli|kuchen|torte",
    "drinks": r"saft|wasser|limonade|cola|rivella|limo\b|kaffee|espresso|cappuccino|tee\b|bier\b|\bwein\b|rotwein|weisswein|sirup|smoothie|getrank|haferdrink|hafermilch|mandelmilch|sojamilch|fanta|panache|soda",
    "staples": r"brot|mehl|\breis|teigwaren|pasta|nudeln|musli|flocken|cerealien|tomatenmark|sauce|sugo|pesto|suppe|pizza|ravioli|konfitu|salz|essig|bohnen|tofu|toast|zopf|auflauf|baguette|gratin|kartoffeltaschen|magronen|hornli|spiralen",
    "dairy": r"milch|rahm|butter|kase|eier|jog(h)?urt|quark|emmental|mozzarella|fondue|raclette|gruyere",
    "meat": r"fleisch|poulet|hahnchen|wurst|fisch|lachs|schinken|speck|rind|schwein|salami|cervelat|thun|forelle|hack|crevetten|sardell|sardin",
    "produce": r"gemuse|frucht|salat|tomaten|gurken|kartoffel|apfel|bananen|beeren|melone|kiwi|mango|mandarine|ananas|peperoni|spinat|aubergine|pilze|spargel",
}

_GARDEN = re.compile(r"\b(?:seeds?|saatgut|saatband|setzlinge?|jungpflanzen?|\w*samen)\b")
_MIXED = re.compile(
    r"\b(?:mix|zubereitung|ersatz|alternative|pulver|nuggets|dippers|cordon|"
    r"bolognese|carbonara|gemusebanane|paniert|mariniert|gewurzt|wurzlake|"
    r"gerauchert|gekocht|gerieben|tomatensauce|konserven|konserve|dosen|kapseln|instant|"
    r"feucht\w*|babynahrung|adult|junior|dreamies|hund|katze|max|huhn|"
    r"pancake|porridge|marzipan|cornichons|sprossen|nectar|zwieback|toast|pita|"
    r"pastagericht|pizzen|curry|flips|pops|sedanini|spaghettini|kinder|"
    r"gerostet|gegrillt\w*|borettane|balsam|dip|halften|nespresso|"
    r"meringues|platzli|doppelrahm|chuechli|fix|fertig|pao|"
    r"auflauf|gratin|rosti|topf|speck|kartoffeltaschen|antipasti|baguette|gefullt|"
    r"sardellen\w*|sardinen|thunfisch\w*|lachsseite|raclettescheiben|schmelzkase\w*|"
    r"gewurz\w*|cinque p|loops|soda|fanta|panache|brausetabletten|kuverture|cailler|"
    r"magronen|hornli|nudeln|spiralen|ab \d+ monat\w*|"
    r"\w*(?:wurst|sauce|marinade|proteinjoghurt)|"
    r"\w*(?:futter|mischung|saft|ketchup|samen|schokolade|riegel|aufstrich|"
    r"keks|geback|teig|zopf|waffeln|fleischkase|paniermehl|kartoffelstock))\b"
)


@lru_cache(maxsize=20000)
def family(name: str) -> str | None:
    """A short German label for a single recognisable product, or no safe family."""
    title = prices.norm(name)
    words = set(title.split())
    labels = {_WORDS[w] for w in words if w in _WORDS}
    if not labels or _GARDEN.search(title):
        return None
    if _MIXED.search(title.replace("apfelsaft", "").replace("orangensaft", "")):
        return None
    if "pasta" in words and not labels.intersection({"Penne", "Spaghetti", "Fusilli"}):
        return None
    if "mit" in words and not (
        ("Lachs" in labels and "mit haut" in title)
        or ("Mineralwasser" in labels and "kohlensaure" in words)
    ):
        return None
    if "Geschirrspültabs" not in labels and ("fur" in words or "geschirrspul" in title):
        return None
    if "Brot" in labels and words.intersection({"helles", "dunkles"}):
        labels.discard("Mehl")
    if "Reis" in labels:
        for rice, varieties in _RICE.items():
            if words.intersection(varieties):
                labels.add(rice)
    if labels.intersection(_RICE):
        labels.discard("Reis")
    if "Kaffee" in labels:
        if words.intersection({"gemahlen", "gemahlener", "gemahlenen"}):
            labels.remove("Kaffee")
            labels.add("Kaffee gemahlen")
        elif "bohnen" in words or "Kaffeebohnen" in labels:
            labels.remove("Kaffee")
            labels.add("Kaffeebohnen")
    if len(labels) != 1:
        return None
    label = labels.pop()
    if label == "Knoblauch" and words.intersection({"oliven", "filets", "dip", "butter"}):
        return None
    if label == "Broccoli" and "potato" in words:
        return None
    if label == "Kaffeebohnen" and "gemahlen" in title:
        return None
    if label == "Mehl" and words.intersection({"helles", "dunkles"}):
        return None
    if label == "Milch" and words.intersection({"kokos", "kokosnuss", "reis", "hafer", "soja"}):
        return None
    if label == "Zucker" and "ohne" in words:
        return None
    if label == "Joghurt Nature" and not words.intersection({"nature", "natur", "naturejoghurt"}):
        return None
    if label == "Kaffee" and words.intersection({"latte", "cappuccino", "kalter", "loslich", "loslicher"}):
        return None
    # Retain the same hard exclusions used by normal list matching.
    if not prices.compatible(label, name):
        return None
    return label


@lru_cache(maxsize=20000)
def category(name: str) -> str:
    if label := family(name):
        return _GROUP[label]
    title = prices.norm(name)
    if _GARDEN.search(title) or re.search(r"\b(?:katzenfutter|hundefutter|tierbedarf|tierfutter)\b", title):
        return "other"
    for key, pattern in _CATEGORY_HINTS.items():
        if re.search(pattern, title):
            return key
    for word in title.split():
        if word in _WORDS:
            return _GROUP[_WORDS[word]]
    return "other"


# Preserve declared requirements even when the product type itself is shared.
_FEATURES = (
    r"\b(?:bio|naturaplan|demeter|organic|biologisch)\b",
    r"(?:laktose|lactose) ?frei|ohne (?:laktose|lactose)",
    r"gluten ?frei|ohne gluten",
    r"\b(?:free from|aha)\b",
    r"vegan|pflanzlich",
    r"vegetarisch",
    r"ohne zucker|zuckerfrei|ungesusst",
    r"entkoffeiniert|koffeinfrei|decaf",
    r"\buht\b|ultrahocherhitzt",
    r"\bpast\b|pasteurisiert",
    r"hochpasteurisiert",
    r"vollkorn|integrale",
    r"\bdemeter\b",
    r"\bfairtrade\b",
    r"\bimport\b",
    r"\bholl\b",
    r"\b(?:express|kochbeutel)\b",
    r"kaltgepresst",
    r"\bsurchoix",
    r"\brezent",
    r"\bextra (?:vergine|virgine|nativ)",
    r"\bfreiland",
    r"\bbodenhaltung",
    r"\bkochbutter",
    r"\b(?:vorzugs|tafel)butter",
    r"\bgeschnetzelt",
    r"\bcherry",
    r"\bparboiled",
    r"\b(?:light|fettarm|fettreduziert|low fett)\b",
    r"\b(?:buffel|bufala|bufflonne)",
    r"\b(?:still|ohne kohlensaure|naturelle)\b",
    r"\b(?:sprudel|kohlensaurehaltig)\b",
    r"\b(?:tk\b|tiefgekuhl|tiefgefror|gefror)",
    r"\bohne haut\b",
    r"\bmit haut\b",
    r"\breibkase\b",
    r"\b(?:ziegen|schaf)",
    r"\b(?:protein|skyr)",
    r"\b(?:griechisch|grecque)",
    r"\b(?:ur)?dinkel",
    r"\bhalbweissbrot\b",
    r"\bruchbrot\b",
    r"\bweissbrot\b",
    r"\b(?:gewurfelt|wurfel)\b",
    r"\bgeschalt\b",
    r"\bungeschalt\b",
    r"\b\w*scheiben\b|geschnitten|gschnitten",
)


_RICE = {
    "Jasminreis": {"jasmin", "jasmine"},
    "Basmatireis": {"basmati"},
    "Sushireis": {"sushi"},
    "Risottoreis": {"risotto", "carnaroli", "vialone", "arborio"},
    "Paellareis": {"paella", "bomba"},
}

# A shared ingredient is not enough when a different preparation, portion
# or cooking property changes what the family can make with it.
_VARIANTS = {
    "Reis": (r"\bnatur", r"\brot", r"\bschwarz"),
    "Kartoffeln": (r"mehlig", r"fest ?kochend", r"vorwiegend", r"raclette", r"patatli|baby"),
    "Haferflocken": (r"fein|zart", r"grob|kernig|grossblatt"),
    "Mozzarella": (r"mini|perline|mozzarelline|piccola", r"stange|cucina"),
    "Gruyère": (r"mittelreif", r"vieux", r"reserve", r"bergkase"),
    "Joghurt Nature": (r"bifidus|lc1", r"kefir", r"stichfest"),
    "Pouletbrust": (r"medaillon", r"spiess"),
    "Lachs": (r"ruckenfilet", r"\bfrisch"),
    "Linsen": (r"\brot", r"\bgrun", r"\bbraun", r"\bgelb", r"beluga"),
    "Passata": (r"basilik|basilic", r"arrabbiata|peperoncin", r"rustica"),
    "Zwiebeln": (r"\brot", r"\bweiss"),
    "Rüebli": (r"snack|baby|mini", r"pariser"),
    "Mineralwasser": (r"medium|wenig kohlensaure", r"classique|mit kohlensaure"),
    "Mehl": (r"knopfli|spatzli", r"semola"),
    "Broccoli": (r"roschen", r"mini"),
    "Kaffee gemahlen": (r"espresso", r"lungo", r"mocca|mokka", r"filterkaffee"),
    "Kaffeebohnen": (r"espresso", r"lungo", r"mocca|mokka"),
}


@lru_cache(maxsize=20000)
def _features(name):
    title = prices.norm(name)
    label = family(name)
    flags = tuple(
        i for i, pattern in enumerate(_FEATURES + _VARIANTS.get(label, ())) if re.search(pattern, title)
    )
    layers = re.search(r"\b(\d+)\s*lagig", title)
    measure = None
    if label == "Eier":
        size = re.search(r"\b(\d{2})\s*g?\s*\+", name, re.IGNORECASE)
        measure = size[1] if size else None
    elif label in {"Gruyère", "Gouda", "Emmentaler"}:
        age = re.search(r"\b(\d+) monate", title)
        measure = age[1] if age else None
    elif label in {"Vollmilch", "Milch", "Joghurt Nature", "Milchdrink", "Halbrahm", "Vollrahm"}:
        fat = re.search(r"(?<![-\d])(\d{1,2}(?:[.,]\d+)?)\s*%", name)
        measure = float(fat[1].replace(",", ".")) if fat else None
    return flags, layers[1] if layers else None, measure


def comparable(a: str, b: str) -> bool:
    """Name-level gate for swaps, before availability, household and quantity checks."""
    label = family(a)
    return bool(label and label == family(b) and _features(a) == _features(b))


@lru_cache(maxsize=20000)
def _purchase_name(name):
    # An amount appended by the catalogue does not make a new alternative.
    return prices.norm(
        re.sub(
            r"\b(?:ca\.?\s*)?(?:\d+\s*[x×]\s*)?\d+(?:[.,]\d+)?\s*(?:kg|g|ml|cl|dl|l|stück|stk|rollen)\b(?!\+)",
            "",
            name,
            flags=re.IGNORECASE,
        )
    )


def _amount(row, label):
    base, scale = prices.UNITS.get(row["unit"], (None, 0))
    amount = row["quantity"] * scale
    if base == "Stk":
        # A single retail pack does not say how many rolls, tablets or eggs it contains.
        if amount != int(amount):
            return None
        if label in {"Eier", "Toilettenpapier", "Geschirrspültabs"}:
            if amount <= 1:
                return None
        elif _GROUP[label] != "produce":
            return None
    elif label in {"Eier", "Toilettenpapier", "Geschirrspültabs"} or (
        base == "l" and (_GROUP[label] in {"produce", "meat"} or "Kaffee" in label)
    ):
        return None
    return (base, amount) if amount > 0 else None


def candidate(receipt: dict, products: list[dict], context: household.Context) -> dict | None:
    """Compare the paid line total to the cost of enough whole packs at the same shop."""
    title = receipt["name"]
    label = family(title)
    if not label or receipt.get("source", "receipt") != "receipt":
        return None
    need = _amount(receipt, label)
    if not need:
        return None
    day = prices.today()
    best = None
    latest = {}
    for product in products:
        name = product["name"]
        if (
            product["shop"] != receipt["shop"]
            or product["source"] not in {"web", "flyer"}
            or not product.get("id")
            or _purchase_name(name) == _purchase_name(title)
            or not comparable(title, name)
            or context.blocked(name)
            or "tiefgekuhlt" in prices.norm(product.get("delivery_note") or "")
        ):
            continue
        # Raw history can still contain yesterday's superseded web price.
        key = (name, product["unit"], product["quantity"], product.get("url"), product.get("condition"))
        if product["source"] == "flyer":
            key = ("flyer", product["id"])
        previous = latest.get(key)
        if previous is None or (product["observed"], product["id"]) > (
            previous["observed"],
            previous["id"],
        ):
            latest[key] = product
    for product in latest.values():
        if product["cents"] >= receipt["cents"] or prices.status(product, day) != "current":
            continue
        size = _amount(product, label)
        if not size or size[0] != need[0]:
            continue
        quote = prices.price_for(receipt, product)
        if not quote or quote["total"] >= receipt["cents"]:
            continue
        if round(quote["packs"] * size[1] / need[1], 9) > 1.5:
            continue
        if product.get("max_packs") is not None and quote["packs"] > product["max_packs"]:
            continue
        rank = (quote["total"], quote["per"], product["name"], product["id"])
        if best is None or rank < best[0]:
            best = (rank, dict(quote, saving=receipt["cents"] - quote["total"]))
    return best[1] if best else None
