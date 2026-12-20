"""Rule-based recipe extraction from a Hindi transcript. No LLM.

Finds every ingredient name in the speech (Devanagari or Hinglish), then the
amount words right before it ("दो कटोरी आटा") or right after it ("आटा दो कटोरी",
"नमक स्वादानुसार"). Produces the same raw shape as the Nova fusion call, so
fusion.finalize() turns it into grams and confidence the same way.
"""
from __future__ import annotations

from . import units
from .ingredients import _INDEX, _fold, _norm, get

MAX_NGRAM = 3
# words that mark an ingredient as an alternative or as NOT used:
# "मलाई वाली या बिना मलाई वाली", "इसकी जगह मिल्क पाउडर", "नहीं तो मलाई", "पिस्ता नहीं डाले"
ALT_MARKERS = {"या", "बिना", "जगह", "नहीं", "नही", "bina", "jagah", "nahi", "nahin", "instead", "without", "optional",
               # optional extras: "आप चाहें तो काजू मिला सकते हैं", "जो भी आपको पसंद हो"
               "चाहे", "चाहें", "चाहो", "पसंद", "सकते", "सकती", "chahe", "chahen", "sakte", "if"}
# a later amount is ADDED to an earlier one only with a word that says so:
# "बाकी का दूध 1/4 कप", "थोड़ा और ... 2 चम्मच घी", "1/4 कप दूध और लगेगा"
MORE_MARKERS = {"बाकी", "बचा", "बची", "बचे", "बचा_हुआ", "more", "remaining", "extra", "एक्स्ट्रा", "दोबारा", "again",
                "फिरसे", "baki", "bacha"}
MORE_VERBS = {"लगेगा", "लगेगी", "लगेंगे", "चाहिए", "डालेंगे", "डालें", "डालिए", "डाल", "मिलाएंगे", "मिला", "ऐड", "add",
              "डालना", "डालते", "लेंगे", "लिया", "लगता"}
# one amount for several things: "ये सारी चीजें 1/4 कप", "दोनों आधा आधा कप", "all of these, one tbsp each"
GROUP_MARKERS = {"सारी", "सारे", "सारा", "सब", "सभी", "दोनों", "तीनों", "चारों", "each", "all", "both", "sab", "sabhi",
                 "dono", "हर", "प्रत्येक"}
GROUP_LOOKBACK = 150   # tokens; also stops at the last ingredient that had its own amount
# words that describe an ingredient and may sit between the amount and its name ("1 कप सफेद उरद दाल")
MODIFIERS = {"सफेद", "सफ़ेद", "काली", "काला", "काले", "लाल", "पीली", "पीला", "सूखी", "सूखा", "सूखे", "सुखी", "पूरी", "पूरा",
             "पूरे", "साबुत", "कश्मीरी", "हरा", "हरी", "हरे", "हर", "ताजा", "ताज़ा", "ताजी", "ताज़ी", "ताजे", "भुना", "भुनी", "भुने", "कच्चा", "कच्ची",
             "पका", "पकी", "उबला", "उबली", "उबले", "अंकुरित", "कुटा", "कुटी", "कुटे", "पिसा", "पिसी", "पिसे", "बारीक",
             "कटा", "कटी", "कटे", "कद्दूकस", "किसा", "किसी", "घिसा", "घिसी", "ठंडा", "ठंडी", "गरम", "गुनगुना",
             "गुनगुनी", "फ्रेश", "मीठा", "मीठी", "गाढ़ा", "white", "black", "red", "dry", "whole", "fresh", "raw",
             "roasted", "chopped", "boiled", "grated", "split", "warm", "hot", "cold", "ओलिव", "olive", "देसी", "शुद्ध",
             "हुआ", "हुए", "हुई"}   # "तीन उबले हुए आलू"
# a generic group word is dropped when the cook also names its members ("ड्राई फ्रूट्स ... काजू, बादाम")
GROUPS = {"mixed_nuts": {"almonds", "cashews", "pistachios", "walnuts", "raisins", "dates", "dried_figs",
                         "dried_apricots", "black_raisins", "makhana", "pine_nuts"}}
ALT_WINDOW = 4
WINDOW = 8   # amount words searched this many tokens before / after the name
WINDOW_CAP = 14   # ... and at most this many tokens counting filler words
# "आधा कप तिल, वजन में 80 ग्राम": a weight the cook states right after a cup measure wins over the cup
WEIGHT_MARKERS = {"वजन", "वज़न", "weight", "यानी", "मतलब", "लगभग", "करीब", "approx", "lagbhag", "karib", "yani"}
WEIGHT_WINDOW = 10
# caption slips fixed only in a context where the other reading makes no sense
_SLIPS = {"आता": "आटा"}            # "रागी का आता" / "डेढ़ का आता": flour, not "comes"
_SLIP_BEFORE = {"का", "के", "की", "ka", "ke"}
_GREEN = {"हरा", "हरी", "हरे", "हर", "hara", "hari"}
SPOON_UNITS = {"tsp", "tbsp", "chammach", "chutki"}
_DO_VERBS = {"डाल", "मिला", "कर", "दे", "रख", "चला", "भून", "पका", "निकाल", "छोड", "छोड़", "ढक", "काट", "हिला",
             "बना", "लगा", "उबाल", "गला", "भिगो", "dal", "daal", "mila", "kar", "de", "rakh", "chala"}


# voiced/unvoiced and aspirated pairs that speech-to-text confuses most
_SOUND_CLASS = str.maketrans({"द": "त", "ध": "त", "थ": "त", "ड": "ट", "ढ": "ट", "ठ": "ट", "ग": "क", "घ": "क",
                              "ख": "क", "ब": "प", "भ": "प", "फ": "प", "ज": "च", "झ": "च", "छ": "च"})


def _sound(word: str) -> str:
    return _fold(word).translate(_SOUND_CLASS)


_NUMBER_SOUNDS = {_sound(w): w for w in list(units.NUMBER_WORDS) + list(units.SAWA) + list(units.PAUNE)
                  if any("\u0900" <= c <= "\u097f" for c in w) and len(_fold(w)) >= 2}


def _tok(s: str) -> list[str]:
    return units._tokens(s)


_FILLER = {"सा", "सी", "से", "भर", "sa", "si", "bhar", "ka", "ki", "ke", "का", "की", "के",
           # adjectives that sit between the amount and the name: "टू टेबल स्पून शुद्ध घी"
           "शुद्ध", "देसी", "ताजा", "ताजी", "घिसा", "घिसी", "हुआ", "हुई", "कटा", "कटी", "बारीक",
           "shudh", "desi", "taza", "ghisa", "hua",
           # "1/4 कप के करीब यह नारियल", "एक छोटी चम्मच हम इसमें कुटी हुई इलायची", "1/4 कप से थोड़ा सा कम हम इसमें घी"
           "करीब", "लगभग", "यह", "ये", "हम", "इसमें", "उसमें", "आप", "कुटी", "कुटा", "पिसी", "पिसा", "कम", "ज्यादा",
           "karib", "lagbhag", "hum", "isme", "ismein", "kuti", "pisi", "kam",
           # who added it, and hedges: "1/4 कटोरी मैंने मूंगफली", "एक टेबल स्पून बल्कि उससे भी थोड़ा ज्यादा मैंने सांभर मसाला"
           "मैंने", "मैने", "हमने", "मैं", "भी", "ही", "बल्कि", "उससे", "इससे", "maine", "humne", "bhi"}
_QTY: set[str] = set(_FILLER)
for _w in list(units.NUMBER_WORDS) + list(units.SAWA) + list(units.PAUNE) + list(units.UNIT_WORDS):
    _QTY.update(_tok(_w))
_QTY.update((units.SMALL | units.BIG) - {"tea", "चाय", "small", "big", "large"})
for _v in units.VAGUE:
    _QTY.update(_tok(_v))


def _is_qty(tok: str) -> bool:
    return tok in _QTY or units._parse_number(tok) is not None


def _match(tokens: list[str], i: int) -> tuple[str, int] | None:
    for n in range(MAX_NGRAM, 0, -1):
        if i + n > len(tokens):
            continue
        cand = _norm(" ".join(tokens[i:i + n]).replace("_", " "))
        if cand in _INDEX:
            return _INDEX[cand], n
    return None


def _trim(words: list[str]) -> str:
    while words and words[0] in _FILLER:
        words = words[1:]
    while words and words[-1] in _FILLER:
        words = words[:-1]
    return " ".join(words).replace("_", " ")


_LAST_SPAN: list = [None]   # (side, frozenset of token positions) of the last _amount() result


def _amount(tokens: list[str], start: int, end: int, sides: str = "ba") -> str:
    """Amount words touching the ingredient name: before it first, else after it."""
    _LAST_SPAN[0] = None
    before = []
    j = start - 1
    while j >= 0 and tokens[j] in MODIFIERS and start - j <= 2:      # "1 कप सफेद | उरद दाल"
        j -= 1
    words = 0     # filler words ("भर के बल्कि उससे भी") don't use up the window, up to a hard cap
    while j >= 0 and start - j <= WINDOW_CAP and words < WINDOW and _is_qty(tokens[j]):
        before.insert(0, tokens[j])
        words += tokens[j] not in _FILLER
        j -= 1
    if "b" in sides and any(t not in _FILLER for t in before):
        _LAST_SPAN[0] = ("b", frozenset(k for k in range(j + 1, start) if tokens[k] not in _FILLER))
        return _trim(before)
    if "a" not in sides:
        return ""
    after = []
    j = end
    while j < len(tokens) and j - end < WINDOW and _is_qty(tokens[j]):
        after.append(tokens[j])
        j += 1
    if any(t not in _FILLER for t in after):
        _LAST_SPAN[0] = ("a", frozenset(k for k in range(end, j) if tokens[k] not in _FILLER))
    return _trim(after)


def _shared_amounts(tokens: list[str], found: dict) -> None:
    """"चाट मसाला 1 छोटा चम्मच हरा धनिया": one amount between two names can't belong to both.
    Decide by this cook's habit: do they say the amount before the name or after it?"""
    spans = {k: v["_span"] for k, v in found.items() if v.get("_span")}
    habit = {"b": 0, "a": 0}
    clashes = []
    keys = list(spans)
    for x in keys:
        for y in keys:
            if spans[x][0] == "a" and spans[y][0] == "b" and spans[x][1] & spans[y][1]:
                clashes.append((x, y))
    clashed = {k for pair in clashes for k in pair}
    for k, (side, _) in spans.items():
        if k not in clashed:
            habit[side] += 1
    for after_key, before_key in clashes:
        if habit["a"] > habit["b"]:          # this cook says "name, amount": the earlier name keeps it
            pos = found[before_key]["_pos"]
            found[before_key]["phrase"] = _amount(tokens, pos[0], pos[1], sides="a")
        else:                                # "amount name" (the usual Hindi order): the later name keeps it
            found[after_key]["phrase"] = ""


def _weight_in(words: list[str]) -> str:
    """'80 ग्राम' if the words hold a number followed by a weight unit, else ''."""
    for k in range(len(words) - 1):
        if units._parse_number(words[k]) is not None and units.UNIT_WORDS.get(words[k + 1]) in ("g", "kg"):
            return f"{words[k]} {words[k + 1]}"
    return ""


def _stated_weight(tokens: list[str], phrase: str, end: int) -> str:
    """A weight said inside the amount ("1/4 कप की लगभग 50 ग्राम") or just after the name
    with a marker ("तिल है वजन में 80 ग्राम"), stopping at the next ingredient."""
    w = _weight_in(phrase.split())
    if w:
        return w
    j = end
    seen_marker = False
    while j < len(tokens) and j - end < WEIGHT_WINDOW:
        if _match(tokens, j):
            break
        seen_marker = seen_marker or tokens[j] in WEIGHT_MARKERS
        if seen_marker:
            w = _weight_in(tokens[j:j + 2])
            if w:
                return w
        j += 1
    return ""


def _adds(tokens: list[str], start: int, end: int) -> bool:
    """Does this mention say "more" ("बाकी का दूध", "दूध और लगेगा", "थोड़ा और घी")?"""
    near = tokens[max(0, start - 6): end + 4]
    if any(t in MORE_MARKERS for t in near):
        return True
    for k in range(max(0, start - 6), min(len(tokens) - 1, end + 4)):
        if tokens[k] == "और" and (tokens[k + 1] in MORE_VERBS or (k > 0 and tokens[k - 1] in ("थोडा", "थोड़ा", "थोडी"))):
            return True
    return False


def _run_amount(tokens: list[str], lo: int, hi: int) -> tuple[str, int, int] | None:
    """The first amount with a number and a unit inside tokens[lo:hi] -> (phrase, start, end)."""
    k = max(lo, 0)
    while k < min(hi, len(tokens)):
        if _is_qty(tokens[k]) and tokens[k] not in _FILLER:
            e = k
            while e < len(tokens) and _is_qty(tokens[e]):
                e += 1
            phrase = _trim(tokens[k:e])
            q, unit = units.parse_quantity(phrase)
            if unit and q and any(units._parse_number(t) is not None for t in tokens[k:e]):
                return phrase, k, e
            k = e
        k += 1
    return None


def _group_amounts(tokens: list[str], mentions: list[tuple[int, str, bool]], found: dict) -> None:
    """Give one amount to every ingredient it covers: "किशमिश, अंजीर, खुबानी ... ये सारी चीजें 1/4 कप",
    "काजू बादाम दोनों आधा आधा कप". Only ingredients that have no amount of their own get it."""
    pos_of = {p: k for p, k, _ in mentions}
    for j, tok in enumerate(tokens):
        distributive = j + 1 < len(tokens) and tok == tokens[j + 1] and units._parse_number(tok) is not None
        if tok not in GROUP_MARKERS and not distributive:
            continue
        hit = _run_amount(tokens, j, j + 6)
        if not hit:
            continue
        phrase, s, e = hit
        if any(p in pos_of for p in range(e, e + 3)):        # the amount belongs to the next ingredient named
            continue
        if distributive:
            phrase = phrase.replace(f"{tok} {tok}", tok, 1)
        since = max([p for p, _, measured in mentions if measured and p < j], default=-1)
        targets = [k for p, k, _ in mentions if max(since + 1, j - GROUP_LOOKBACK) <= p < j]
        for key in dict.fromkeys(targets):
            if key in found and _score(found[key]["phrase"]) < 2:
                found[key]["phrase"] = phrase
                found[key]["group"] = True


def _score(phrase: str) -> int:
    """3 = a stated weight, 2 = amount with a unit, 1 = bare number or vague words, 0 = nothing."""
    if not phrase:
        return 0
    qty, unit = units.parse_quantity(phrase)
    return 3 if unit in ("g", "kg") else 2 if unit else 1


def _stream(transcript: dict | None) -> tuple[list[str], list[float]]:
    """All caption/segment tokens as one stream, so "दो" at the end of one line
    still reaches "किलो गाजर" at the start of the next."""
    toks, times = [], []
    for seg in (transcript or {}).get("segments", []):
        st = units._tokens(seg["text"], canon=False)
        if not st:
            continue
        dur = max(float(seg.get("end", seg["t"])) - float(seg["t"]), 0.1)
        for k, tok in enumerate(st):
            toks.append(tok)
            times.append(round(float(seg["t"]) + dur * k / len(st), 1))
    toks = units._canon_units(toks, times)     # spoons and their size words, also across caption lines
    for k in range(1, len(toks)):
        if toks[k] in _SLIPS and toks[k - 1] in _SLIP_BEFORE:
            toks[k] = _SLIPS[toks[k]]
        # speech-to-text mishears number words ("दो कप" -> "तो कप"): right before a unit, a word that
        # sounds like a number (same consonants up to voicing, vowel length folded) is that number
        if toks[k] in units.UNIT_WORDS and not _is_qty(toks[k - 1]):
            toks[k - 1] = _NUMBER_SOUNDS.get(_sound(toks[k - 1]), toks[k - 1])
        # "धनिया पाउडर डाल दो": after a verb, "दो" means "give/put", not the number two
        nxt = toks[k + 1] if k + 1 < len(toks) else ""
        unit_next = _is_qty(nxt) and nxt not in _FILLER and units._parse_number(nxt) is None   # "दो चम्मच"
        if toks[k] in ("दो", "do") and toks[k - 1] in _DO_VERBS and not unit_next:
            toks[k] = "दो_v"
    # glue two-word units that a caption line break split apart ("टेबल" | "स्पून")
    i = 0
    while i < len(toks) - 1:
        pair = toks[i] + "_" + toks[i + 1]
        if pair in units.UNIT_WORDS:
            toks[i:i + 2] = [pair]
            times[i:i + 2] = [times[i]]
        i += 1
    return toks, times


def extract(transcript: dict | None, events: list[dict] | None = None, min_video_conf: float = 85.0) -> dict:
    found: dict[str, dict] = {}
    alt_only: dict[str, float] = {}
    toks, times = _stream(transcript)
    last_flour: tuple[str, int] | None = None
    mentions: list[tuple[int, str, bool]] = []
    i = 0
    while i < len(toks):
        m = _match(toks, i)
        if not m:
            i += 1
            continue
        key, n = m
        # "रागी का आटा ... डेढ़ का आटा": a bare "आटा" soon after a specific flour is that flour
        if key == "atta" and last_flour and i - last_flour[1] <= 25:
            key = last_flour[0]
        if key.endswith("_atta"):
            last_flour = (key, i)
        phrase = _amount(toks, i, i + n)
        span = _LAST_SPAN[0]
        weight = _stated_weight(toks, phrase, i + n)
        if weight and weight != phrase:
            phrase, span = weight, None
        # a bare "धनिया" measured in spoons is the ground spice; leaves are "हरा धनिया" or a handful
        if key == "coriander_leaves" and n == 1 and (i == 0 or toks[i - 1] not in _GREEN) \
                and units.parse_quantity(phrase)[1] in SPOON_UNITS:
            key = "coriander_powder"
        window = toks[max(0, i - ALT_WINDOW): i + n + ALT_WINDOW]
        if not phrase and any(w in ALT_MARKERS for w in window):
            alt_only.setdefault(key, times[i])   # only an alternative mention so far
            i += n
            continue
        prev = found.get(key)
        mentions.append((i, key, _score(phrase) >= 2))
        if prev is not None and _score(phrase) >= 2 and _score(prev["phrase"]) >= 2 and _adds(toks, i, i + n):
            prev["phrase"] = f"{prev['phrase']} + {phrase}"      # the same ingredient, added in parts
            i += n
            continue
        # keep the first mention's time, but take a later mention's amount if it is more specific
        if prev is None or _score(phrase) > _score(prev["phrase"]):
            ing = get(key)
            found[key] = {"name": key, "name_hi": ing.hi, "phrase": phrase, "quantity": None,
                          "unit": None, "t": prev["t"] if prev else times[i], "source": "speech",
                          "_span": span, "_pos": (i, i + n)}
        i += n
    for e in events or []:
        key = e.get("ingredient")
        if not key:
            continue
        if key in found:
            if abs(float(e["t"]) - float(found[key]["t"])) <= 20:
                found[key]["source"] = "both"
        elif e.get("confidence", 100) >= min_video_conf:
            ing = get(key)
            found[key] = {"name": key, "name_hi": ing.hi if ing else key, "phrase": "", "quantity": None,
                          "unit": None, "t": e["t"], "source": "video"}
    _shared_amounts(toks, found)
    for v in found.values():
        v.pop("_span", None)
        v.pop("_pos", None)
    _group_amounts(toks, mentions, found)
    for group, members in GROUPS.items():
        if group in found and members & found.keys() and not found[group]["phrase"]:
            del found[group]
    items = sorted(found.values(), key=lambda x: x["t"])
    return {"title": None, "servings": None, "ingredients": items, "steps": []}
