"""Rule-based recipe extraction from a Hindi transcript. No LLM.

Finds every ingredient name in the speech (Devanagari or Hinglish), then the
amount words right before it ("दो कटोरी आटा") or right after it ("आटा दो कटोरी",
"नमक स्वादानुसार"). Produces the same raw shape as the Nova fusion call, so
fusion.finalize() turns it into grams and confidence the same way.
"""
from __future__ import annotations

from . import units
from .ingredients import _INDEX, _norm, get

MAX_NGRAM = 3
# words that mark an ingredient as an alternative or as NOT used:
# "मलाई वाली या बिना मलाई वाली", "इसकी जगह मिल्क पाउडर", "नहीं तो मलाई", "पिस्ता नहीं डाले"
ALT_MARKERS = {"या", "बिना", "जगह", "नहीं", "नही", "bina", "jagah", "nahi", "nahin", "instead", "without", "optional"}
ALT_WINDOW = 4
WINDOW = 8   # amount (+ filler) words searched this many tokens before / after the name
# "आधा कप तिल, वजन में 80 ग्राम": a weight the cook states right after a cup measure wins over the cup
WEIGHT_MARKERS = {"वजन", "वज़न", "weight", "यानी", "मतलब", "लगभग", "करीब", "approx", "lagbhag", "karib", "yani"}
WEIGHT_WINDOW = 10
# caption slips fixed only in a context where the other reading makes no sense
_SLIPS = {"आता": "आटा"}            # "रागी का आता" / "डेढ़ का आता": flour, not "comes"
_SLIP_BEFORE = {"का", "के", "की", "ka", "ke"}


def _tok(s: str) -> list[str]:
    return units._tokens(s)


_FILLER = {"सा", "सी", "से", "भर", "sa", "si", "bhar", "ka", "ki", "ke", "का", "की", "के",
           # adjectives that sit between the amount and the name: "टू टेबल स्पून शुद्ध घी"
           "शुद्ध", "देसी", "ताजा", "ताजी", "घिसा", "घिसी", "हुआ", "हुई", "कटा", "कटी", "बारीक",
           "shudh", "desi", "taza", "ghisa", "hua",
           # "1/4 कप के करीब यह नारियल", "एक छोटी चम्मच हम इसमें कुटी हुई इलायची", "1/4 कप से थोड़ा सा कम हम इसमें घी"
           "करीब", "लगभग", "यह", "ये", "हम", "इसमें", "उसमें", "आप", "कुटी", "कुटा", "पिसी", "पिसा", "कम", "ज्यादा",
           "karib", "lagbhag", "hum", "isme", "ismein", "kuti", "pisi", "kam"}
_QTY: set[str] = set(_FILLER)
for _w in list(units.NUMBER_WORDS) + list(units.SAWA) + list(units.PAUNE) + list(units.UNIT_WORDS):
    _QTY.update(_tok(_w))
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


def _amount(tokens: list[str], start: int, end: int) -> str:
    """Amount words touching the ingredient name: before it first, else after it."""
    before = []
    j = start - 1
    while j >= 0 and start - j <= WINDOW and _is_qty(tokens[j]):
        before.insert(0, tokens[j])
        j -= 1
    if any(t not in _FILLER for t in before):
        return _trim(before)
    after = []
    j = end
    while j < len(tokens) and j - end < WINDOW and _is_qty(tokens[j]):
        after.append(tokens[j])
        j += 1
    return _trim(after)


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
        st = _tok(seg["text"])
        if not st:
            continue
        dur = max(float(seg.get("end", seg["t"])) - float(seg["t"]), 0.1)
        for k, tok in enumerate(st):
            toks.append(tok)
            times.append(round(float(seg["t"]) + dur * k / len(st), 1))
    for k in range(1, len(toks)):
        if toks[k] in _SLIPS and toks[k - 1] in _SLIP_BEFORE:
            toks[k] = _SLIPS[toks[k]]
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
        phrase = _stated_weight(toks, phrase, i + n) or phrase
        window = toks[max(0, i - ALT_WINDOW): i + n + ALT_WINDOW]
        if not phrase and any(w in ALT_MARKERS for w in window):
            alt_only.setdefault(key, times[i])   # only an alternative mention so far
            i += n
            continue
        prev = found.get(key)
        # keep the first mention's time, but take a later mention's amount if it is more specific
        if prev is None or _score(phrase) > _score(prev["phrase"]):
            ing = get(key)
            found[key] = {"name": key, "name_hi": ing.hi, "phrase": phrase, "quantity": None,
                          "unit": None, "t": prev["t"] if prev else times[i], "source": "speech"}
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
    items = sorted(found.values(), key=lambda x: x["t"])
    return {"title": None, "servings": None, "ingredients": items, "steps": []}
