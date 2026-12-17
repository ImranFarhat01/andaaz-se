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
WINDOW = 4   # amount words searched this many tokens before / after the name


def _tok(s: str) -> list[str]:
    return units._tokens(s)


_FILLER = {"सा", "सी", "से", "भर", "sa", "si", "bhar", "ka", "ki", "ke", "का", "की", "के"}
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


def _amount(tokens: list[str], start: int, end: int) -> str:
    """Amount words touching the ingredient name: before it first, else after it."""
    before = []
    j = start - 1
    while j >= 0 and start - j <= WINDOW and _is_qty(tokens[j]):
        before.insert(0, tokens[j])
        j -= 1
    if any(t not in _FILLER for t in before):
        return " ".join(before).replace("_", " ")
    after = []
    j = end
    while j < len(tokens) and j - end < WINDOW and _is_qty(tokens[j]):
        after.append(tokens[j])
        j += 1
    return " ".join(after).replace("_", " ") if any(t not in _FILLER for t in after) else ""


def extract(transcript: dict | None, events: list[dict] | None = None, min_video_conf: float = 85.0) -> dict:
    found: dict[str, dict] = {}
    for seg in (transcript or {}).get("segments", []):
        toks = _tok(seg["text"])
        if not toks:
            continue
        dur = max(float(seg.get("end", seg["t"])) - float(seg["t"]), 0.1)
        i = 0
        while i < len(toks):
            m = _match(toks, i)
            if not m:
                i += 1
                continue
            key, n = m
            phrase = _amount(toks, i, i + n)
            t = round(float(seg["t"]) + dur * i / len(toks), 1)
            prev = found.get(key)
            # keep the first mention, but upgrade it if a later mention gives the amount
            if prev is None or (not prev["phrase"] and phrase):
                ing = get(key)
                found[key] = {"name": key, "name_hi": ing.hi, "phrase": phrase, "quantity": None,
                              "unit": None, "t": prev["t"] if prev else t, "source": "speech"}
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
