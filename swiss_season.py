"""Offline Swiss harvest calendar for fresh produce. Sources and exceptions in docs/Saison.md."""

import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class _Crop:
    label: str
    kind: str
    months: tuple[int, ...]
    stored: tuple[int, ...]
    url: str


def _months(start: int, end: int) -> tuple[int, ...]:
    if start <= end:
        return tuple(range(start, end + 1))
    return (*range(1, end + 1), *range(start, 13))


def _words(text: str) -> list[str]:
    text = unicodedata.normalize("NFKD", text.casefold())
    return re.findall("[a-z]+", "".join(c for c in text if not unicodedata.combining(c)))


# Label, source page, harvest period, additional storage period, accepted whole-word aliases.
_VEGETABLES = [
    (
        "Tomaten",
        "tomate",
        (4, 11),
        None,
        "Tomate Rispentomaten Rispentomate Cherrytomaten Cherrytomate Datteltomaten Datteltomate "
        "Strauchtomaten Strauchtomate Fleischtomaten Fleischtomate Perettitomaten Cocktailtomaten",
    ),
    (
        "Gurken",
        "gurke",
        (4, 9),
        None,
        "Gurke Salatgurke Salatgurken Schlangengurke Schlangengurken Minigurken",
    ),
    ("Broccoli", "broccoli", (5, 11), None, "Brokkoli"),
    ("Zucchetti", "zucchetti", (5, 10), None, "Zucchini Zucchinis Zucchettis"),
    (
        "Rüebli",
        "karotte-bundkarotte",
        (6, 10),
        (11, 5),
        "Ruebli Rübli Karotte Karotten Möhre Möhren Bundkarotten",
    ),
    ("Randen", "rande", (6, 10), (11, 5), "Rande Bete"),
    ("Knollensellerie", "knollensellerie", (6, 10), (11, 5), ""),
    ("Auberginen", "aubergine", (4, 10), None, "Aubergine"),
    ("Peperoni", "peperoni", (6, 10), None, "Peperonis Paprika Gemüsepaprika"),
    ("Blumenkohl", "blumenkohl", (5, 11), None, ""),
    ("Kohlrabi", "kohlrabi", (4, 11), None, "Kohlräbli Kohlraben"),
    ("Erbsen", "erbsen", (6, 7), None, "Erbse Gartenerbsen"),
    ("Bohnen", "bohnen", (6, 10), None, "Gartenbohnen Buschbohnen Stangenbohnen"),
    ("Eisbergsalat", "eisbergsalat", (5, 10), None, ""),
    ("Rucola", "rucola", (4, 10), None, "Rauke"),
    ("Nüsslisalat", "nuesslisalat", (1, 12), None, "Nuesslisalat Feldsalat"),
    ("Fenchel", "fenchel", (5, 11), None, "Knollenfenchel"),
    ("Spinat", "spinat", (3, 11), None, "Blattspinat Babyspinat"),
    ("Radieschen", "radieschen", (3, 12), None, "Radiesli"),
    ("Lauch", "lauch", (1, 12), None, "Porree"),
    ("Federkohl", "federkohl", (10, 3), None, "Grünkohl Kale"),
    ("Spargeln", "gruenspargel", (4, 6), None, "Spargel Grünspargel Bleichspargel Weissspargel"),
    ("Zwiebeln", "zwiebel", (6, 10), (11, 5), "Zwiebel Speisezwiebeln"),
    ("Kartoffeln", "kartoffel", (6, 10), (11, 5), "Kartoffel Erdäpfel"),
    ("Kürbis", "kuerbis", (8, 10), (11, 2), "Kuerbis Kürbisse Speisekürbis"),
    ("Rosenkohl", "rosenkohl", (9, 11), (12, 1), ""),
]
_FRUITS = [
    ("Erdbeeren", "erdbeere", (4, 10), None, "Erdbeere"),
    ("Himbeeren", "himbeeren", (6, 10), None, "Himbeere"),
    ("Heidelbeeren", "heidelbeeren", (6, 9), None, "Heidelbeere Blaubeeren Blaubeere"),
    ("Brombeeren", "brombeeren", (6, 10), None, "Brombeere"),
    ("Johannisbeeren", "johannisbeeren", (6, 9), None, "Johannisbeere"),
    ("Kirschen", "kirschen", (6, 7), None, "Kirsche Chriesi"),
    ("Zwetschgen", "zwetschge", (7, 9), None, "Zwetschge Zwetschken"),
    ("Äpfel", "apfel", (7, 10), (11, 6), "Apfel Aepfel Tafeläpfel"),
    ("Birnen", "birne", (8, 10), (11, 5), "Birne Tafelbirnen"),
    ("Aprikosen", "aprikosen", (6, 9), None, "Aprikose"),
]

_CROPS: dict[str, _Crop] = {}
_ALIASES: dict[str, _Crop] = {}
for kind, rows in (("vegetable", _VEGETABLES), ("fruit", _FRUITS)):
    for label, slug, harvest, stored, aliases in rows:
        url = (
            f"https://www.swissfruit.ch/de/fruit/{slug}/"
            if kind == "fruit"
            else f"https://www.gemuese.ch/gemuesearten/{slug}"
        )
        crop = _Crop(label, kind, _months(*harvest), _months(*stored) if stored else (), url)
        _CROPS[label] = crop
        for alias in _words(label + " " + aliases):
            _ALIASES[alias] = crop


# Accept known descriptors instead of attempting to enumerate every possible processed food.
_DESCRIPTORS = set(
    _words(
        "bio demeter knospe ch schweizer schweizerische schweiz swiss ip suisse aus der region für regional "
        "migros m budget coop naturaplan prix garantie qualité lidl aldi denner ottos unique "
        "frisch frische frischer frischen lagerware roh lose offen unverpackt im beutel netz schale bund packung sack "
        "ca à x kg g gramm stk stück klasse i ii extra gross grosse kleiner klein kleine mini baby premium "
        "rot rote roter gelb gelbe bunt bunte grün grüne grüner weiss weisse weisser schwarz schwarze "
        "frankreich spanien italien niederlande deutschland portugal marokko es it fr de nl"
    )
)
_VARIETIES = {
    "Tomaten": "cherry cocktail dattel rispen strauch peretti san marzano roma snack kumato",
    "Gurken": "snack",
    "Peperoni": "spitz snack",
    "Äpfel": "gala braeburn gravensteiner golden delicious pink lady jazz elstar jonagold boskoop granny smith süss säuerlich",
    "Birnen": "kaiser alexander conférence williams guter luise abate",
    "Kartoffeln": "festkochend festkochende mehligkochend mehligkochende mehlig kochend vorwiegend",
    "Kürbis": "butternut hokkaido oranger knirps",
}
_VARIETY_WORDS = {key: set(_words(value)) for key, value in _VARIETIES.items()}
_PROCESSED = re.compile(
    r"tief ?(?:ge)?kue?hl|tiefgefro|gefror|gefrie|getrocknet|gedorrt|"
    r"konserv|eingelegt|eingemacht|saft|smoothie|passiert|gehackt|gekocht|pasteurisiert|\bdosen|"
    r"\b(?:tk|frozen|dose|glas|glasern|puree|pulver|sauce|jus|surgele[es]*|surgelat[aeio])\b"
)


def _identify(name: str, note: str) -> _Crop | None:
    if note and (_PROCESSED.search(" ".join(_words(note))) or re.search(r"[-−]\s*\d+\s*°", note)):
        return None
    words = set(_words(name))
    crops = {_ALIASES[w] for w in words if w in _ALIASES}
    if len(crops) != 1:
        return None
    crop = crops.pop()
    if crop.label == "Bohnen" and words.intersection({"weiss", "weisse", "rote", "schwarze"}):
        return None
    qualifiers = words - _ALIASES.keys() - _DESCRIPTORS
    if qualifiers and not qualifiers.issubset(_VARIETY_WORDS.get(crop.label, ())):
        return None
    return crop


# Prefer freshly harvested options in a similar culinary role. Stored fruit fills winter gaps.
_SALAD = ("Nüsslisalat", "Radieschen", "Gurken", "Tomaten", "Rucola", "Eisbergsalat", "Fenchel")
_COOKING = ("Lauch", "Federkohl", "Broccoli", "Blumenkohl", "Zucchetti", "Kohlrabi", "Rosenkohl")
_FRUIT = ("Erdbeeren", "Himbeeren", "Heidelbeeren", "Kirschen", "Zwetschgen", "Äpfel", "Birnen")


def _alternatives(crop: _Crop, month: int) -> list[str]:
    if crop.kind == "fruit":
        candidates = _FRUIT
    elif crop.label in _SALAD:
        candidates = _SALAD + ("Rüebli",)
    else:
        candidates = _COOKING + ("Rüebli",)
    fresh = [label for label in candidates if month in _CROPS[label].months]
    if fresh:
        return fresh[:3]
    return [f"{label} (Lagerware)" for label in candidates if month in _CROPS[label].stored][:3]


def check(name: str, month: int, note: str = "") -> dict | None:
    """Classify Swiss harvest timing, independent of actual origin, cost or shop stock."""
    if not name or type(month) is not int or not 1 <= month <= 12:
        return None
    crop = _identify(name, note)
    if not crop:
        return None
    status = "in" if month in crop.months else "stored" if month in crop.stored else "out"
    return dict(
        label=crop.label,
        kind=crop.kind,
        months=list(crop.months),
        status=status,
        url=crop.url,
        alternatives=_alternatives(crop, month) if status == "out" else [],
    )
