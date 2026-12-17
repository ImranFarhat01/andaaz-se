"""convert_measure: turn 'do katori atta' into grams. Plain, testable code.

The model never does arithmetic. It only reports the phrase it heard; this
module parses the number and the unit and multiplies by the units table.

Unit volumes come from data/units.json. Measure your own katori / mutthi /
chutki on a kitchen scale and put the grams under "calibration" there: a
calibrated value always wins over volume x density.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path

from .ingredients import Ingredient, lookup_ingredient

UNITS_FILE = Path(__file__).resolve().parent.parent / "data" / "units.json"


def load_units(path: Path = UNITS_FILE) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


_UNITS = load_units()

# --- number words -----------------------------------------------------------
NUMBER_WORDS = {
    "ek": 1, "एक": 1, "one": 1, "a": 1, "an": 1,
    "do": 2, "दो": 2, "two": 2,
    "teen": 3, "तीन": 3, "three": 3,
    "char": 4, "chaar": 4, "चार": 4, "four": 4,
    "paanch": 5, "panch": 5, "पांच": 5, "पाँच": 5, "five": 5,
    "chhe": 6, "che": 6, "छह": 6, "छः": 6, "six": 6,
    "saat": 7, "सात": 7, "seven": 7,
    "aath": 8, "आठ": 8, "eight": 8,
    "nau": 9, "नौ": 9, "nine": 9,
    "das": 10, "दस": 10, "ten": 10,
    "aadha": 0.5, "adha": 0.5, "aadhi": 0.5, "आधा": 0.5, "आधी": 0.5, "half": 0.5,
    "pao": 0.25, "paav": 0.25, "पाव": 0.25, "quarter": 0.25,
    "dedh": 1.5, "डेढ़": 1.5, "डेढ": 1.5,
    "dhai": 2.5, "dhaai": 2.5, "ढाई": 2.5,
    # English numbers as Hindi speakers say them, written in Devanagari by auto-captions
    "वन": 1, "टू": 2, "थ्री": 3, "फोर": 4, "फाइव": 5, "सिक्स": 6, "हाफ": 0.5, "क्वार्टर": 0.25,
}
SAWA = {"sawa", "sava", "सवा"}      # +0.25  (sawa do = 2.25)
PAUNE = {"paune", "pone", "पौने"}   # -0.25  (paune do = 1.75)
UNICODE_FRACTIONS = {"½": 0.5, "¼": 0.25, "¾": 0.75, "⅓": 1 / 3, "⅔": 2 / 3}
DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# --- unit words -> unit id in units.json ------------------------------------
UNIT_WORDS: dict[str, str] = {
    # katori (small bowl)
    "katori": "katori", "katoree": "katori", "कटोरी": "katori", "bowl": "katori",
    # handful
    "mutthi": "mutthi", "muththi": "mutthi", "mutti": "mutthi", "मुट्ठी": "mutthi", "handful": "mutthi",
    # pinch
    "chutki": "chutki", "chutkee": "chutki", "चुटकी": "chutki", "pinch": "chutki",
    # spoons
    "chammach": "chammach", "chamach": "chammach", "chammich": "chammach", "चम्मच": "chammach", "spoon": "chammach",
    "tsp": "tsp", "teaspoon": "tsp", "चाय_का_चम्मच": "tsp", "chai_ka_chammach": "tsp",
    "tbsp": "tbsp", "tablespoon": "tbsp", "टेबल_स्पून": "tbsp", "टेबलस्पून": "tbsp", "table_spoon": "tbsp",
    "टी_स्पून": "tsp", "टीस्पून": "tsp", "tea_spoon": "tsp", "स्पून": "chammach", "bada_chammach": "tbsp", "बड़ा_चम्मच": "tbsp", "बडा_चम्मच": "tbsp",
    "chhota_chammach": "tsp", "chota_chammach": "tsp", "छोटा_चम्मच": "tsp",
    "chhoti_chammach": "tsp", "choti_chammach": "tsp", "छोटी_चम्मच": "tsp",
    "badi_chammach": "tbsp", "बडी_चम्मच": "tbsp",
    # cups / glasses
    "cup": "cup", "cups": "cup", "कप": "cup", "spoons": "chammach", "teaspoons": "tsp", "tablespoons": "tbsp",
    "katoris": "katori", "glasses": "glass", "glass": "glass", "gilas": "glass", "गिलास": "glass",
    "kadchhi": "ladle", "karchi": "ladle", "kalchhi": "ladle", "करछी": "ladle", "ladle": "ladle",
    # metric
    "g": "g", "gm": "g", "gram": "g", "grams": "g", "gms": "g", "ग्राम": "g",
    "kg": "kg", "kilo": "kg", "किलो": "kg", "केजी": "kg", "किलोग्राम": "kg",
    "ml": "ml", "एमएल": "ml", "l": "l", "litre": "l", "liter": "l", "लीटर": "l",
    # pieces
    "piece": "piece", "pieces": "piece", "nos": "piece", "pcs": "piece", "dana": "piece", "dane": "piece",
    "kali": "piece", "kaliyan": "piece", "कली": "piece", "कलियां": "piece", "टुकड़ा": "piece", "tukda": "piece",
}

# phrases with no usable amount -> grams is None, confidence low
VAGUE = {
    "thoda", "thodi", "thoda sa", "thodi si", "थोड़ा", "थोड़ी", "थोड़ा सा", "थोड़ी सी",
    "swaad anusaar", "swad anusar", "swaadanusaar", "स्वाद अनुसार", "स्वादानुसार",
    "zaroorat anusaar", "jarurat anusar", "ज़रूरत अनुसार", "जरूरत अनुसार", "as needed",
    "to taste", "andaaz se", "andaz se", "अंदाज़ से", "अंदाज से",
}


@dataclass
class Measure:
    phrase: str
    ingredient: str | None      # canonical key
    quantity: float | None      # parsed number (e.g. 2 for "do katori")
    unit: str | None            # unit id (katori, tsp, g ...)
    grams: float | None         # final grams (or ml for liquids, see `out_unit`)
    out_unit: str               # "g" or "ml"
    method: str                 # calibration | volume*density | piece | metric | vague | unparsed
    vague: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def _tokens(phrase: str) -> list[str]:
    s = unicodedata.normalize("NFC", phrase).lower().translate(DEVANAGARI_DIGITS)
    s = s.replace("\u093c", "")  # nukta
    for k, v in UNICODE_FRACTIONS.items():
        s = s.replace(k, f" {v} ")
    # glue multi-word units so they become one token
    for multi in ("chai ka chammach", "चाय का चम्मच", "bada chammach", "बड़ा चम्मच", "बडा चम्मच",
                  "chhota chammach", "chota chammach", "छोटा चम्मच",
                  "chhoti chammach", "choti chammach", "छोटी चम्मच", "badi chammach", "बड़ी चम्मच", "बडी चम्मच",
                  "टेबल स्पून", "टी स्पून", "table spoon", "tea spoon"):
        s = s.replace(multi, multi.replace(" ", "_"))
    s = re.sub(r"(\d)([a-z\u0900-\u097f])", r"\1 \2", s)   # "200g" -> "200 g"
    s = s.replace("½", " 0.5 ")
    s = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", s)          # keep decimal points: "1.5 tsp"
    s = re.sub(r"[,;:!?()\"'।]", " ", s)
    return s.split()


_VAGUE_NORM = {" ".join(_tokens(v)) for v in VAGUE}


def _parse_number(tok: str) -> float | None:
    if tok in NUMBER_WORDS:
        return float(NUMBER_WORDS[tok])
    try:
        return float(Fraction(tok)) if "/" in tok else float(tok)
    except (ValueError, ZeroDivisionError):
        return None


def parse_quantity(phrase: str) -> tuple[float | None, str | None]:
    """'do katori' -> (2.0, 'katori'); 'sawa cup' -> (1.25, 'cup'); 'ek chutki' -> (1.0, 'chutki')."""
    toks = _tokens(phrase)
    qty: float | None = None
    unit: str | None = None
    adjust = 0.0
    for t in toks:
        if t in SAWA:
            adjust = 0.25
            continue
        if t in PAUNE:
            adjust = -0.25
            continue
        n = _parse_number(t)
        if n is not None and unit is None:
            # "1 1/2" -> 1.5
            qty = n if qty is None else qty + n
            continue
        if t in UNIT_WORDS and unit is None:
            unit = UNIT_WORDS[t]
    if qty is None and (adjust or unit):
        qty = 1.0
    if qty is not None:
        qty += adjust
        if qty <= 0:
            qty = None
    return qty, unit


def is_vague(phrase: str) -> bool:
    p = " ".join(_tokens(phrase))
    return any(v in p for v in _VAGUE_NORM)


def _round(x: float) -> float:
    if x >= 20:
        return float(round(x))
    if x >= 2:
        return round(x * 2) / 2
    return round(x, 2)


def convert_measure(phrase: str, ingredient: str | Ingredient | None,
                    quantity: float | None = None, unit: str | None = None,
                    units: dict | None = None) -> Measure:
    """Grams (or ml for liquids) for a spoken amount of an ingredient.

    `quantity` / `unit` are optional hints (e.g. from the model); the phrase
    parse wins when it finds something.
    """
    units = units or _UNITS
    ing = ingredient if isinstance(ingredient, Ingredient) else lookup_ingredient(ingredient or "")
    key = ing.key if ing else None
    out_unit = "ml" if (ing and ing.liquid) else "g"

    p_qty, p_unit = parse_quantity(phrase or "")
    qty = p_qty if p_qty is not None else quantity
    u = p_unit or (UNIT_WORDS.get(unit.lower(), unit.lower()) if unit else None)

    def result(grams, method, vague=False):
        return Measure(phrase, key, qty, u, None if grams is None else _round(grams), out_unit, method, vague)

    if u is None or qty is None:
        if is_vague(phrase or ""):
            return result(None, "vague", vague=True)
        if qty is not None and ing and ing.piece_g:   # "do pyaaz"
            u = "piece"
        else:
            return result(None, "unparsed", vague=is_vague(phrase or ""))

    # metric units
    if u in ("g", "kg"):
        g = qty * (1000 if u == "kg" else 1)
        if out_unit == "ml" and ing:
            g = g / ing.density
        return result(g, "metric")
    if u in ("ml", "l"):
        ml = qty * (1000 if u == "l" else 1)
        return result(ml if out_unit == "ml" else ml * (ing.density if ing else 1.0), "metric")

    if u == "piece":
        if ing and ing.piece_g:
            return result(qty * ing.piece_g, "piece")
        return result(None, "unparsed")

    # home calibration (weighed grams per 1 unit of this ingredient) wins
    cal = units.get("calibration", {}).get(u, {})
    if key and cal.get(key) is not None:
        g = qty * float(cal[key])
        if out_unit == "ml" and ing:
            g = g / ing.density
        return result(g, "calibration")

    vol = units.get("volumes_ml", {}).get(u)
    if vol is None:
        return result(None, "unparsed")
    ml = qty * float(vol)
    if out_unit == "ml":
        return result(ml, "volume")
    density = ing.density if ing else float(units.get("default_density", 0.6))
    return result(ml * density, "volume*density")
