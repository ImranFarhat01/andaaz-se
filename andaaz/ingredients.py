"""Ingredient names: Hindi / Hinglish / Devanagari -> one canonical ingredient.

Plain code, no model. Each entry carries the density (g per ml) used by
convert_measure and, for things counted by the piece, a typical weight.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Ingredient:
    key: str                 # canonical id, e.g. "atta"
    en: str                  # English name
    hi: str                  # Hindi (Devanagari) display name
    density: float           # grams per ml, for volume units
    piece_g: float | None = None   # grams per piece ("2 pyaaz")
    liquid: bool = False     # report in ml instead of g
    aliases: tuple[str, ...] = field(default_factory=tuple)


_I = Ingredient
INGREDIENTS: list[Ingredient] = [
    # flours and grains
    _I("atta", "whole wheat flour", "आटा", 0.53, aliases=("aata", "ata", "atta", "gehun ka atta", "wheat flour", "गेहूं का आटा", "flour", "आटे", "aate", "गेहूं", "gehun", "gehu")),
    _I("maida", "all-purpose flour", "मैदा", 0.53, aliases=("refined flour", "plain flour", "मेदा", "मैडा", "मेडा", "maida", "meda")),
    _I("besan", "gram flour", "बेसन", 0.45, aliases=("chickpea flour",)),
    _I("makki_atta", "maize flour", "मक्की का आटा", 0.6, aliases=("makki ka atta", "makka atta", "corn flour", "मक्के का आटा")),
    _I("suji", "semolina", "सूजी", 0.7, aliases=("sooji", "rava", "rawa", "semolina", "रवा")),
    _I("rice", "rice", "चावल", 0.85, aliases=("chawal", "chaawal")),
    _I("poha", "flattened rice", "पोहा", 0.35, aliases=()),
    _I("moong_dal", "split yellow moong lentils", "मूंग दाल", 0.8, aliases=("moong ki dal", "मूंग की दाल")),
    _I("toor_dal", "pigeon pea lentils", "अरहर दाल", 0.8, aliases=("arhar dal", "tur dal", "तुअर दाल")),
    _I("chana_dal", "split chickpea lentils", "चना दाल", 0.8, aliases=()),
    _I("urad_dal", "black gram lentils", "उड़द दाल", 0.8, aliases=("urad", "उड़द")),
    # fats and liquids
    _I("ghee", "ghee", "घी", 0.91, aliases=("desi ghee", "देसी घी")),
    _I("oil", "oil", "तेल", 0.92, liquid=True, aliases=("tel", "refined oil", "cooking oil")),
    _I("mustard_oil", "mustard oil", "सरसों का तेल", 0.92, liquid=True, aliases=("sarson ka tel", "sarso ka tel")),
    _I("butter", "butter", "मक्खन", 0.91, aliases=("makhan", "makkhan")),
    _I("water", "water", "पानी", 1.0, liquid=True, aliases=("paani", "pani")),
    _I("milk", "milk", "दूध", 1.03, liquid=True, aliases=("doodh", "dudh")),
    _I("cream", "cream", "मलाई", 1.0, liquid=True, aliases=("malai", "fresh cream")),
    _I("curd", "yogurt", "दही", 1.03, aliases=("dahi", "yoghurt", "curd")),
    _I("khoya", "khoya / mawa", "खोया", 0.6, aliases=("khoa", "mawa", "मावा")),
    # sweeteners
    _I("sugar", "sugar", "चीनी", 0.85, aliases=("cheeni", "chini", "shakkar", "शक्कर")),
    _I("jaggery", "jaggery", "गुड़", 0.7, aliases=("gud", "gur", "गुड")),
    # salt and spices (powders ~0.5 g/ml, seeds ~0.4 g/ml)
    _I("salt", "salt", "नमक", 1.2, aliases=("namak",)),
    _I("turmeric", "turmeric powder", "हल्दी", 0.5, aliases=("haldi", "haldi powder")),
    _I("red_chilli_powder", "red chilli powder", "लाल मिर्च", 0.5, aliases=("lal mirch", "laal mirch", "mirch powder", "lal mirch powder", "लाल मिर्च पाउडर")),
    _I("coriander_powder", "coriander powder", "धनिया पाउडर", 0.45, aliases=("dhaniya powder", "dhania powder", "pisa dhaniya")),
    _I("garam_masala", "garam masala", "गरम मसाला", 0.45, aliases=()),
    _I("cumin", "cumin seeds", "जीरा", 0.4, aliases=("jeera", "zeera", "jira")),
    _I("mustard_seeds", "mustard seeds", "राई", 0.6, aliases=("rai", "sarson ke dane", "sarson", "सरसों")),
    _I("hing", "asafoetida", "हींग", 0.6, aliases=("heeng", "asafoetida")),
    _I("ajwain", "carom seeds", "अजवाइन", 0.4, aliases=("ajwayan", "ajvain")),
    _I("cardamom", "green cardamom", "इलायची", 0.4, piece_g=0.2, aliases=("elaichi", "ilaichi", "ilayachi")),
    _I("cardamom_powder", "cardamom powder", "इलायची पाउडर", 0.45, aliases=("elaichi powder", "ilaichi powder")),
    _I("ginger", "ginger", "अदरक", 0.6, piece_g=10, aliases=("adrak", "adrak paste")),
    _I("garlic", "garlic cloves", "लहसुन", 0.6, piece_g=4, aliases=("lahsun", "lehsun", "lasun", "garlic")),
    _I("alsi", "flaxseed", "अलसी", 0.55, aliases=("flaxseed", "flax seeds", "flaxseeds", "alsi ke beej", "फ्लेक्सीड")),
    _I("til", "sesame seeds", "तिल", 0.55, aliases=("sesame", "safed til")),
    _I("gond", "edible gum", "गोंद", 0.6, aliases=("gondh", "edible gum", "गोंड")),
    _I("dry_coconut", "dry coconut (grated)", "सूखा नारियल", 0.35, aliases=("sukha nariyal", "nariyal", "नारियल", "coconut", "desiccated coconut", "gola", "गोला", "copra")),
    _I("fennel", "fennel seeds", "सौंफ", 0.4, aliases=("saunf", "sonf", "सौफ", "सोंफ", "fennel")),
    _I("tea_leaves", "tea leaves", "चाय पत्ती", 0.35, aliases=("chai patti", "chai patti", "patti")),
    # vegetables (counted by piece)
    _I("onion", "onion", "प्याज", 0.6, piece_g=110, aliases=("pyaaz", "pyaz", "kanda")),
    _I("tomato", "tomato", "टमाटर", 0.6, piece_g=100, aliases=("tamatar",)),
    _I("potato", "potato", "आलू", 0.65, piece_g=150, aliases=("aloo", "alu")),
    _I("carrot", "carrot", "गाजर", 0.45, piece_g=80, aliases=("gajar", "grated carrot", "kaddukas gajar")),
    _I("green_chilli", "green chilli", "हरी मिर्च", 0.5, piece_g=3, aliases=("hari mirch",)),
    _I("coriander_leaves", "coriander leaves", "हरा धनिया", 0.15, aliases=("hara dhaniya", "dhaniya patti", "dhaniya", "धनिया")),
    _I("methi", "fenugreek leaves", "मेथी", 0.15, aliases=("methi ke patte", "fenugreek")),
    _I("sarson_saag", "mustard greens", "सरसों का साग", 0.15, aliases=("sarson ka saag", "sarson saag")),
    _I("palak", "spinach", "पालक", 0.15, aliases=("spinach",)),
    # --- wider Indian pantry (added Day 1 night) ---
    _I("oats", "rolled oats", "ओट्स", 0.35, aliases=("oats", "jai", "जई", "rolled oats")),
    _I("walnuts", "walnuts", "अखरोट", 0.45, piece_g=4, aliases=("akhrot", "walnut")),
    _I("makhana", "fox nuts (makhana)", "मखाना", 0.15, aliases=("makhane", "मखाने", "phool makhana", "fox nuts", "lotus seeds")),
    _I("pistachios", "pistachios", "पिस्ता", 0.5, piece_g=0.7, aliases=("pista", "pistachio")),
    _I("dates", "dates", "खजूर", 0.6, piece_g=8, aliases=("khajur", "khajoor")),
    _I("peanuts", "peanuts", "मूंगफली", 0.6, aliases=("moongfali", "mungfali", "groundnut", "peanut")),
    _I("black_pepper", "black pepper", "काली मिर्च", 0.45, aliases=("kali mirch", "black pepper", "pepper", "काली मिर्च पाउडर", "kali mirch powder")),
    _I("cinnamon", "cinnamon", "दालचीनी", 0.45, piece_g=1, aliases=("dalchini", "dal chini", "दाल चीनी", "cinnamon powder", "दालचीनी पाउडर")),
    _I("dry_ginger", "dry ginger powder", "सोंठ", 0.45, aliases=("saunth", "sonth", "सौंठ", "dry ginger", "dry ginger powder", "सोंठ पाउडर")),
    _I("cloves", "cloves", "लौंग", 0.4, piece_g=0.1, aliases=("laung", "clove")),
    _I("bay_leaf", "bay leaf", "तेज पत्ता", 0.1, piece_g=0.2, aliases=("tej patta", "tejpatta", "bay leaves")),
    _I("nutmeg", "nutmeg", "जायफल", 0.5, aliases=("jaiphal", "नटमेग", "जायफ़ल")),
    _I("saffron", "saffron", "केसर", 0.2, aliases=("kesar", "zafran")),
    _I("fenugreek_seeds", "fenugreek seeds", "मेथी दाना", 0.7, aliases=("methi dana", "methi seeds")),
    _I("kasuri_methi", "dried fenugreek leaves", "कसूरी मेथी", 0.1, aliases=("kasoori methi", "kasuri methi")),
    _I("amchur", "dry mango powder", "अमचूर", 0.45, aliases=("amchoor", "amchur powder", "aamchur")),
    _I("chaat_masala", "chaat masala", "चाट मसाला", 0.5, aliases=()),
    _I("kashmiri_chilli", "Kashmiri red chilli powder", "कश्मीरी लाल मिर्च", 0.45, aliases=("kashmiri mirch", "kashmiri lal mirch")),
    _I("baking_soda", "baking soda", "मीठा सोडा", 0.9, aliases=("soda", "baking soda", "meetha soda", "खाने का सोडा")),
    _I("baking_powder", "baking powder", "बेकिंग पाउडर", 0.8, aliases=()),
    _I("lemon", "lemon juice", "नींबू", 1.0, piece_g=30, aliases=("nimbu", "nimbu ras", "lemon juice", "नींबू का रस")),
    _I("tamarind", "tamarind", "इमली", 0.6, aliases=("imli",)),
    _I("paneer", "paneer", "पनीर", 0.5, aliases=("cottage cheese",)),
    _I("condensed_milk", "condensed milk", "कंडेंस्ड मिल्क", 1.3, aliases=("condensed milk", "milkmaid", "मिल्कमेड")),
    _I("milk_powder", "milk powder", "मिल्क पाउडर", 0.5, aliases=("milk powder", "doodh powder")),
    _I("honey", "honey", "शहद", 1.4, aliases=("shahad",)),
    _I("cornflour", "cornflour", "कॉर्नफ्लोर", 0.5, aliases=("cornflour", "corn starch", "arrowroot", "अरारोट")),
    _I("bajra_atta", "pearl millet flour", "बाजरे का आटा", 0.55, aliases=("bajra", "bajra atta", "बाजरा")),
    _I("ragi_atta", "finger millet flour", "रागी का आटा", 0.55, aliases=("ragi", "nachni", "रागी")),
    _I("jowar_atta", "sorghum flour", "ज्वार का आटा", 0.55, aliases=("jowar", "ज्वार")),
    _I("sabudana", "tapioca pearls", "साबूदाना", 0.65, aliases=("sago", "sabudana")),
    _I("vermicelli", "vermicelli", "सेवई", 0.3, aliases=("sevai", "seviyan", "सेवइयां", "vermicelli")),
    _I("rajma", "kidney beans", "राजमा", 0.8, aliases=()),
    _I("chole", "chickpeas", "छोले", 0.8, aliases=("kabuli chana", "chickpeas", "chana", "काबुली चना")),
    _I("masoor_dal", "red lentils", "मसूर दाल", 0.8, aliases=("masoor",)),
    _I("peas", "green peas", "मटर", 0.6, aliases=("matar", "peas")),
    _I("cauliflower", "cauliflower", "गोभी", 0.4, piece_g=600, aliases=("gobhi", "phool gobhi", "फूलगोभी")),
    _I("radish", "radish", "मूली", 0.5, piece_g=150, aliases=("mooli",)),
    _I("beetroot", "beetroot", "चुकंदर", 0.6, piece_g=150, aliases=("chukandar", "beet")),
    _I("bottle_gourd", "bottle gourd", "लौकी", 0.5, piece_g=700, aliases=("lauki", "ghiya", "घीया")),
    _I("capsicum", "capsicum", "शिमला मिर्च", 0.3, piece_g=120, aliases=("shimla mirch", "bell pepper")),
    _I("bathua", "bathua greens", "बथुआ", 0.15, aliases=()),
    _I("curry_leaves", "curry leaves", "करी पत्ता", 0.1, piece_g=0.1, aliases=("kadi patta", "curry patta", "कढ़ी पत्ता")),
    _I("mint", "mint leaves", "पुदीना", 0.1, aliases=("pudina", "mint")),
    _I("sweet_potato", "sweet potato", "शकरकंद", 0.65, piece_g=200, aliases=("shakarkand", "shakarkandi")),
    _I("egg", "egg", "अंडा", 1.0, piece_g=50, aliases=("anda", "ande", "अंडे", "eggs")),
    # dry fruits
    _I("almonds", "almonds", "बादाम", 0.55, piece_g=1.2, aliases=("badam", "badaam", "almond")),
    _I("cashews", "cashews", "काजू", 0.55, piece_g=1.5, aliases=("kaju", "cashew")),
    _I("raisins", "raisins", "किशमिश", 0.6, piece_g=0.5, aliases=("kishmish", "raisin")),
]



def _load_extra() -> None:
    """data/lexicon.json: more ingredients (each density with its source) and extra spellings for the ones above."""
    import json
    from pathlib import Path
    f = Path(__file__).resolve().parent.parent / "data" / "lexicon.json"
    if not f.exists():
        return
    data = json.loads(f.read_text(encoding="utf-8"))
    known = {i.key for i in INGREDIENTS}
    for e in data.get("ingredients", []):
        if e["key"] in known:
            continue
        INGREDIENTS.append(Ingredient(e["key"], e["en"], e["hi"], float(e["density"]), e.get("piece_g"),
                                      bool(e.get("liquid")), tuple(e.get("aliases", ()))))
        known.add(e["key"])
    for k, extra in data.get("aliases", {}).items():
        for n, ing in enumerate(INGREDIENTS):
            if ing.key == k:
                INGREDIENTS[n] = Ingredient(ing.key, ing.en, ing.hi, ing.density, ing.piece_g, ing.liquid,
                                            tuple(dict.fromkeys((*ing.aliases, *extra))))


_load_extra()
_BY_KEY = {i.key: i for i in INGREDIENTS}


_NASAL_CLUSTER = re.compile("[नमङणञ]\u094d(?=[\u0915-\u0939])")   # न्/म् before a consonant -> anusvara


def _fold(s: str) -> str:
    """Spelling-insensitive Devanagari: नींबू/निम्बू, इलायची/इलाइची, राई/राइ, धनिये/धनिया, सौंफ/सौफ़ all meet.
    Long and short vowels, anusvara and chandrabindu, nasal clusters, ya-glides and the oblique -e ending."""
    s = s.replace("\u093c", "").replace("\u0901", "\u0902")
    s = _NASAL_CLUSTER.sub("\u0902", s)
    s = s.replace("ी", "ि").replace("ू", "ु").replace("ई", "इ").replace("ऊ", "उ")
    s = re.sub(r"े(?=\s|$)", "ा", s)          # धनिये -> धनिया, बड़े -> बड़ा
    s = s.replace("ाय", "ाइ").replace("ये", "ए")
    return s


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFC", s).strip().lower()
    # drop nukta differences and common filler words
    s = _fold(s)
    for filler in (" ka ", " ki ", " ke ", " का ", " की ", " के "):
        s = s.replace(filler, " ")
    return " ".join(s.split())


_INDEX: dict[str, str] = {}
for _ing in INGREDIENTS:
    for _name in (_ing.key, _ing.key.replace("_", " "), _ing.en, _ing.hi, *_ing.aliases):
        _INDEX.setdefault(_norm(_name), _ing.key)


def get(key: str) -> Ingredient | None:
    return _BY_KEY.get(key)


def lookup_ingredient(name: str, cutoff: float = 0.82) -> Ingredient | None:
    """Map 'dhaniya', 'हल्दी', 'Haldi powder' ... to one canonical Ingredient."""
    if not name:
        return None
    n = _norm(name)
    if n in _INDEX:
        return _BY_KEY[_INDEX[n]]
    # try without trailing generic words
    for suffix in (" powder", " पाउडर", " paste", " seeds", " dana", " dane"):
        if n.endswith(suffix) and n[: -len(suffix)] in _INDEX:
            return _BY_KEY[_INDEX[n[: -len(suffix)]]]
    match = difflib.get_close_matches(n, list(_INDEX), n=1, cutoff=cutoff)
    return _BY_KEY[_INDEX[match[0]]] if match else None
