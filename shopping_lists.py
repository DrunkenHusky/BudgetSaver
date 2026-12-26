"""Local, price-free shopping list proposals. Never infer payments from a list."""

import re
from fractions import Fraction

from prices import unit_name

_UNITS = r"(?:kg|kilo(?:gramm)?|g|gramm|ml|dl|cl|l|liter|Stk\.?|Stück|Stueck|pcs)"
_NUM = r"(?:\d*[¼½¾⅓⅔⅛]|\d+/\d+|\d+(?:[.,]\d+)?)"
_AMOUNT = rf"(?:(?P<count>\d{{1,3}})\s*[x×*]\s*)?(?P<amount>{_NUM})\s*(?P<unit>{_UNITS})"
_FRONT = re.compile(rf"^{_AMOUNT}\s+(?P<name>.+)$", re.I)
_END = re.compile(rf"^(?P<name>.+?)\s+{_AMOUNT}$", re.I)
_COUNT = re.compile(rf"^({_NUM})(?:\s*[x×*]\s*|\s+)(.+)$", re.I)
_OTHER = re.compile(
    r"^(?:Päckchen|TL|EL|Prisen?|Packung(?:en)?|Pck\.?|Esslöffel|Teelöffel|Bund)\s+",
    re.I,
)
_HEADING = re.compile(
    r"^(?:Einkauf(?:sliste|szettel)?|Lebensmittel|Zutaten|Wocheneinkauf|Obst|Gemüse|Früchte(?: und| &) Gemüse|Vorrat|Milchprodukte|Getränke|Haushalt|Fleisch|Backwaren|Notizen|Menge Zutaten):?$",
    re.I,
)
_FRACTIONS = {"½": 0.5, "¼": 0.25, "¾": 0.75, "⅓": 1 / 3, "⅔": 2 / 3, "⅛": 0.125}


def _number(text):
    if text[-1] in _FRACTIONS:
        return int(text[:-1] or 0) + _FRACTIONS[text[-1]]
    return float(Fraction(text.replace(",", ".")))


def _line(line):
    # For a range use the upper amount and flag it for review.
    line, check = re.subn(rf"^{_NUM}\s*[-–]\s*(?=\d)", "", line)
    line = re.sub(r"^ca\.\s*", "", line, flags=re.I)
    measured = _FRONT.match(line) or _END.match(line)
    amount, unit = 1, "Stk"
    if measured:
        amount = int(measured["count"] or 1) * _number(measured["amount"])
        unit = unit_name(measured["unit"])
        name = measured["name"]
    elif count := _COUNT.match(line):
        amount, name = _number(count[1]), count[2]
        if measure := _OTHER.match(name):
            name = name[measure.end() :]
            amount, check = 1, True
    else:
        name = line
    if re.search(r"\s+oder\s+", name, re.I):
        name = re.split(r"\s+oder\s+", name, 1, flags=re.I)[0].split(",", 1)[0]
        check = True
    name = re.sub(
        r",\s*(?:gerieben|gehackt|weich|verquirlt|gepresst|in Stücken|nach Belieben|z\.\s*B\.|Raumtemperatur|abgeriebene\b).*$",
        "",
        name,
        flags=re.I,
    )
    name = re.sub(
        r"\s+zum\s+(?:Dünsten|Garnieren|Backen|Bestreichen|Auswallen)$",
        "",
        name,
        flags=re.I,
    )
    name = re.sub(r"^kleine[rs]?\s+", "", name.strip(), flags=re.I).strip(" ,:*-")
    name = re.sub(r"\b(mehligkochend|festkochend)(?:e|er|es)\b\*?", r"\1", name, flags=re.I)
    if name.lower() in {"knoblauchzehe", "knoblauchzehen"}:
        name, amount, unit, check = "Knoblauch", 1, "Stk", True
    if name.lower() in {"butterflöckli", "butterflocken"}:
        name, check = "Butter", True
    if not (0.001 <= amount <= 100000 and 1 <= len(name) <= 120 and re.search(r"[^\W\d_]{2}", name)):
        raise ValueError()
    return dict(name=name, quantity=round(amount, 6), unit=unit), bool(check)


def parse(text, limit, warnings):
    items = []
    review, skipped = [], 0
    for row in _rows(text):
        line = " ".join(row.split())
        if not line or re.match(r"^(?:\[[xX]\]|[✓✔☑])", line):
            continue
        line = re.sub(r"^(?:[-•▪*☐□]|\[\s*\]|\d+[.)](?=\s))\s*", "", line)
        if not line or line.endswith(":") or _HEADING.fullmatch(line):
            continue
        if len(items) >= limit:
            warnings.append(f"Nur die ersten {limit} Artikel wurden übernommen.")
            break
        if (
            len(line) > 180
            or re.search(
                r"\b(?:CHF|Total|MwSt|TWINT|Visa|Mastercard|Kassenbon|EUR)\b|https?://|@|[€$]",
                line,
                re.I,
            )
            or re.search(r"\d[.,]\d{2}\s*[A-D]?$", line)
            or re.search(
                r"\b(?:ofenfeste Form|Backform|Backblech|Portionen|Personen)\b",
                line,
                re.I,
            )
        ):
            skipped += 1
            continue
        try:
            item, check = _line(line)
        except (ValueError, ZeroDivisionError, OverflowError):
            skipped += 1
            continue
        if check:
            review.append(item["name"])
        items.append(item)
    if skipped:
        warnings.append(f"{skipped} Zeile(n) ausgelassen. Bitte mit der Vorlage vergleichen.")
    if review:
        warnings.append(
            "Bei Varianten gilt die erste Zutat, bei Spannen die obere Menge und bei Küchenmassen eine Packung. Prüfe bitte "
            + ", ".join(review[:6])
        )
    if len({i["name"].casefold() for i in items}) < len(items):
        warnings.append("Artikel kommen mehrfach vor. Prüfe die Gesamtmenge und entferne doppelte Zeilen.")
    if not items:
        warnings.append("Keine Artikel erkannt. Nutze eine Zeile pro Produkt ohne Preis.")
    return items


def _rows(text):
    # An unmeasured seasoning list can contain several groceries. Commas in
    # decimal amounts, named products and preparation notes are not separators.
    seasonings = {"salz", "pfeffer", "muskat", "muskatnuss", "paprika", "zimt", "curry", "chili"}
    for line in text.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) > 1 and all(part.casefold() in seasonings for part in parts):
            yield from parts
        else:
            yield line
