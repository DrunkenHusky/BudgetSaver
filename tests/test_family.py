import pytest

from prices import matches, price_for
from sources.supermarkets import _migros


@pytest.mark.parametrize(
    "query,wrong,right",
    [
        ("Lachs", "Blätterteig-Minis Lachs & Spinat", "ASC Lachsfilets"),
        ("Lachs", "Graved Lachs", "Lachs aus Norwegen"),
        ("Mozzarella", "Mozzarella Sticks", "Mozzarella Light"),
        ("Lachs", "Onigiri Lachs-Edamame", "Bio Wildlachsfilet"),
        ("Lachs", "Vegane Alternative zu Lachs", "Lachsrückenfilet"),
        ("Toilettenpapier", "Feuchtes Toilettenpapier", "M-Budget WC-Papier"),
        ("WC-Papier", "Toilettenpapier feucht", "Toilettenpapier 4-lagig"),
        ("Gruyère", "Le Gruyère Schmelzkäse 10 Scheiben", "Gruyère Hartkäse"),
        ("Linsen", "Spaghetti aus roten Linsen", "Linsen grün"),
        ("Pouletbrust", "Pouletbrust hauchdünn Curry", "Pouletbrust Filet"),
        ("Brokkoli", "Broccoli Suppe", "Bio Broccoli"),
    ],
)
def test_family_choices(query, wrong, right):
    assert matches(query, right)
    assert not matches(query, wrong)
    assert matches(wrong, wrong)


def test_roll_counts():
    [raw] = _migros(
        dict(
            migrosId="11",
            title="M-Budget · Wc-Papier · 3-lagig",
            offer=dict(quantity="12x200 Blatt", price=dict(effectiveValue=4.50)),
        ),
        "2026-12-26",
    )
    assert raw["quantity"] == 12 and raw["unit"] == "Stk"
    item = dict(name="Toilettenpapier", unit="Stk", quantity=8)
    assert price_for(item, dict(raw, cents=450, source="web"))["total"] == 450
    assert price_for(item, dict(raw, cents=450, source="web", quantity=1)) is None
