"""Swiss grocery home-delivery tariffs. All amounts are integer CHF centimes.

Quote the qualifying goods value for ONE merchant and ONE order, before delivery
charges, deposits and credits. A quote cannot establish availability at an address.
"""

from datetime import date

from config import today

# Reviewed 26 December 2026. The Coop tariff pages were readable in indexed
# excerpts only. Their tier boundaries were cross-checked against the cited table.
_MIGROS = "https://support.migros.ch/hc/de/articles/4407886873618-Lieferkostenrichtlinie"
_MIGROS_HELP = "https://www.migros.ch/de/content/online-shop-service-einkauf-und-lieferung"
_PACKAGING = "https://www.migros.ch/de/content/online-shop-sustainability-verpackung-bei-migros-online"
_WELCOME = "https://www.migros.ch/de/content/online-shop-offer-willkommensangebot"
_WELCOME_END = date(2026, 12, 31)
_COOP = "https://www.coop.ch/de/promotionen/gratislieferung_ab_200.html"
_COOP_CHECK = "https://www.schweiz.blog/coop-ch-vs-migros-online/"
_ALDI = "https://www.aldi-suisse.ch/de/onlineshop"
_ALDI_CLOSURE = (
    "https://www.blick.ch/wirtschaft/aldi-schweiz-stoppt-lieferdienst-aldi-now-ende-august/z1vtbjx"
)


def terms(shop: str) -> dict:
    """Public terms only. Neither a live availability check nor a checkout quote."""
    common = dict(shop=shop, available=True, first_order_available=False, first_order_until=None)
    if shop == "migros":
        welcome = today() <= _WELCOME_END
        notes = [
            "Der Mindestwert bezieht sich auf die Ware ohne Lieferung, Depots und Gutschriften.",
            "Mit gültigem Lieferpass entfallen Lieferkosten und Zeitfensterzuschlag. Der Passpreis ist separat.",
            "Papiertaschen sind gratis. Mit Lieferpass ist auch die PET-Rückgabe kostenlos.",
            "Bleibt die Tiefkühlbox bei dir, zahlst du CHF 20 Depot. Nach der Rückgabe erhältst du eine Gutschrift.",
            "Gib Kühltaschen innert vier Monaten zurück. Sonst fallen CHF 5 pro Bestellung an.",
        ]
        if welcome:
            notes.append(
                "Bis 31.12.2026 ist die erste Lieferung ab CHF 99 einmal pro Haushalt gratis. "
                "Ob ein Zeitfensterzuschlag entfällt, bitte im Shop prüfen."
            )
        return dict(
            common,
            label="Migros Online",
            minimum=9900,
            slots=[0, 100, 200],
            tariff="Ab CHF 99 kostet die Lieferung CHF 7.90, ab CHF 160 noch CHF 4.90, ab CHF 200 ist sie gratis. "
            "Je nach Auslastung kommen CHF 0, 1 oder 2 hinzu.",
            first_order_available=welcome,
            first_order_until=_WELCOME_END.isoformat(),
            source=_MIGROS,
            sources=[_MIGROS, _MIGROS_HELP, _PACKAGING, _WELCOME],
            notes=notes,
        )
    if shop == "coop":
        return dict(
            common,
            label="Coop Supermarkt",
            minimum=9990,
            slots=[0, 500],
            tariff="Ab CHF 99.90 kostet die Lieferung CHF 7.90, ab CHF 160 noch CHF 4.90. "
            "Ab CHF 200 entfällt die Grundgebühr. Lieferung am gleichen Tag kostet zusätzlich CHF 5, sofern verfügbar.",
            source=_COOP,
            sources=[_COOP, _COOP_CHECK],
            notes=[
                "Die Schätzung stützt sich auch auf den Tarifvergleich von Schweiz.blog. "
                "Bitte die Lieferkosten vor der Bestellung bei Coop prüfen.",
                "Allfällige Zusatzkosten für Getränke oder Kühlung sind nicht bestätigt und nicht eingerechnet.",
            ],
        )
    if shop == "aldi":
        return dict(
            common,
            label="ALDI NOW",
            available=False,
            minimum=None,
            slots=[],
            tariff="ALDI NOW hat die Hauslieferung in der Schweiz Ende August 2026 eingestellt.",
            source=_ALDI,
            sources=[_ALDI, _ALDI_CLOSURE],
            notes=[
                "In der offiziellen Schweizer Shopübersicht ist kein Lebensmittel-Lieferdienst aufgeführt."
            ],
        )
    raise ValueError("Für diesen Laden sind keine Lieferkonditionen erfasst.")


def quote(
    shop: str,
    subtotal: int,
    *,
    slot: int | None = None,
    delivery_pass: bool = False,
    first_order: bool = False,
) -> dict:
    """Return a shipping estimate. Null totals indicate a missing slot or ineligible order.

    slot is a surcharge in centimes. None means standard (non-same-day) Coop delivery,
    or an unselected Migros time slot. Pass and welcome benefits are explicitly opt-in.
    """
    if type(subtotal) is not int or subtotal < 0:
        raise ValueError("Der Warenwert muss in ganzen, nicht negativen Rappen vorliegen.")
    if type(delivery_pass) is not bool or type(first_order) is not bool:
        raise ValueError("Lieferpass und Erstbestellung müssen ausdrücklich ausgewählt werden.")
    rules = terms(shop)
    if slot is not None and (type(slot) is not int or slot not in rules["slots"]):
        raise ValueError("Unbekannter Lieferzuschlag für diesen Laden.")
    if shop != "migros" and (delivery_pass or first_order):
        raise ValueError("Lieferpass und Erstbestellung sind nur für Migros Online hinterlegt.")
    if first_order and delivery_pass:
        raise ValueError("Bitte nur einen Migros-Vorteil wählen.")
    result = dict(
        rules,
        subtotal=subtotal,
        eligible=False,
        shortfall=None,
        shipping=None,
        surcharge=None,
        total=None,
        total_min=None,
        total_max=None,
        delivery_pass=delivery_pass,
        first_order=False,
    )
    if not rules["available"]:
        return result
    result["shortfall"] = max(0, rules["minimum"] - subtotal)
    if result["shortfall"]:
        result["notes"].insert(0, "Mindestbestellwert noch nicht erreicht. Keine Lieferung berechnet.")
        return result
    result["eligible"] = True
    shipping = 790 if subtotal < 16000 else 490 if subtotal < 20000 else 0
    if shop == "coop" and slot is None:
        slot = 0
    if delivery_pass:
        shipping = slot = 0
    elif first_order:
        if rules["first_order_available"]:
            result["first_order"] = True
            shipping = 0
        else:
            result["notes"].insert(0, "Willkommensangebot abgelaufen. Es gilt der reguläre Tarif.")
    result.update(shipping=shipping, surcharge=slot)
    if slot is None:
        result["notes"].insert(0, "Der Zuschlag steht erst bei der Wahl des Lieferfensters fest.")
        result.update(
            total_min=subtotal + shipping + min(rules["slots"]),
            total_max=subtotal + shipping + max(rules["slots"]),
        )
    else:
        total = subtotal + shipping + slot
        result.update(total=total, total_min=total, total_max=total)
    return result
