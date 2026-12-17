import pytest

from andaaz.ingredients import lookup_ingredient
from andaaz.units import convert_measure, parse_quantity

UNITS = {"volumes_ml": {"katori": 150, "mutthi": 50, "chutki": 0.4, "chammach": 15, "tsp": 5,
                        "tbsp": 15, "cup": 240, "glass": 250, "ladle": 60},
         "default_density": 0.6, "calibration": {"katori": {"atta": 120}}}


@pytest.mark.parametrize("phrase,ingredient,expected,unit", [
    ("do katori", "suji", 210, "g"),              # 2 x 150 ml x 0.7
    ("दो कटोरी", "सूजी", 210, "g"),                # same in Devanagari
    ("ek katori", "atta", 120, "g"),               # home calibration wins
    ("aadha cup", "sugar", 102, "g"),              # 0.5 x 240 x 0.85
    ("1/2 cup", "cheeni", 102, "g"),
    ("2 cups", "milk", 480, "ml"),
    ("डेढ़ कप", "दूध", 360, "ml"),                 # liquids in ml
    ("sawa cup", "doodh", 300, "ml"),              # 1.25 x 240
    ("paune do cup", "pani", 420, "ml"),           # 1.75 x 240
    ("ek chutki", "hing", 0.24, "g"),              # 0.4 ml x 0.6
    ("एक चुटकी", "नमक", 0.48, "g"),
    ("ek mutthi", "chawal", 42.5, "g"),            # 50 x 0.85
    ("do chammach", "ghee", 27.5, "g"),            # 2 x 15 x 0.91 = 27.3 -> 27.5
    ("ek bada chammach", "ghee", 13.5, "g"),       # tbsp 15 x 0.91 = 13.65 -> 13.5
    ("chhota chammach", "haldi", 2.5, "g"),        # tsp 5 x 0.5
    ("ek chai ka chammach", "jeera", 2, "g"),      # 5 x 0.4
    ("200g", "besan", 200, "g"),
    ("1 kg", "gajar", 1000, "g"),
    ("आधा लीटर", "दूध", 500, "ml"),
    ("do pyaaz", "pyaz", 220, "g"),                # 2 pieces x 110
    ("5 kali", "lahsun", 20, "g"),
])
def test_conversions(phrase, ingredient, expected, unit):
    m = convert_measure(phrase, ingredient, units=UNITS)
    assert m.grams == pytest.approx(expected, rel=0.03), m
    assert m.out_unit == unit


@pytest.mark.parametrize("phrase", ["thoda sa", "स्वादानुसार", "namak swaad anusaar", "थोड़ा सा घी"])
def test_vague_amounts_have_no_grams(phrase):
    m = convert_measure(phrase, "namak", units=UNITS)
    assert m.grams is None and m.vague


def test_model_hint_used_when_phrase_has_no_amount():
    m = convert_measure("", "ghee", quantity=1, unit="katori", units=UNITS)
    assert m.grams == pytest.approx(136.5, rel=0.01)


def test_parse_quantity():
    assert parse_quantity("dhai katori") == (2.5, "katori")
    assert parse_quantity("१ कप") == (1.0, "cup")
    assert parse_quantity("katori") == (1.0, "katori")


@pytest.mark.parametrize("name,key", [("Haldi", "turmeric"), ("हल्दी", "turmeric"), ("dhaniya", "coriander_leaves"),
                                      ("elaichi powder", "cardamom_powder"), ("gaajar", "carrot"),
                                      ("makki ka atta", "makki_atta"), ("sarson ka tel", "mustard_oil")])
def test_lookup(name, key):
    assert lookup_ingredient(name).key == key


def test_unknown_ingredient():
    assert lookup_ingredient("xyz blah") is None


def test_decimal_amounts_are_not_split():
    from andaaz.units import parse_quantity
    assert parse_quantity("1.5 tsp") == (1.5, "tsp")
    assert parse_quantity("0.25 cup.") == (0.25, "cup")
