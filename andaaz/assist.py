"""Help the user fix what the video can't tell us. Plain code, no model.

1. caption_flags   words in the captions that speech-to-text often gets wrong ("हेल्दी" heard as
                   "हल्दी"), and amounts that are followed by no known ingredient, so the user can
                   correct them before the amounts are read.
2. add_questions   a three-tap question per ingredient where the amount depends on the kitchen:
                   "how big is your katori?", "how many teaspoons?", "how much is thoda sa?".
                   The browser applies the answer and remembers kitchen sizes for next time.
3. add_estimates   for an ingredient named with no amount, the usual range from published recipes
                   of the same dish, scaled to the main ingredient's measured amount.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from . import rules, units
from .ingredients import get

PRIORS = Path(__file__).resolve().parent.parent / "data" / "priors.json"

# --- 1. caption check --------------------------------------------------------
# word (normalised) -> (likely meant, why). Only pairs seen in real Hindi auto-captions.
CONFUSABLE = {
    "हल्दी": (["हेल्दी"], "Auto-captions often write “healthy” (हेल्दी) as turmeric (हल्दी)."),
    "गोल्ड": (["गुड़"], "Jaggery (गुड़) is often heard as “gold” (गोल्ड)."),
    "गोल्डन": (["गोल्डन", "गुड़"], "Could be “golden”, or jaggery (गुड़) misheard."),
    "मीठी": (["मेथी", "मीठी"], "Fenugreek (मेथी) and sweet (मीठी) sound alike."),
    "नमकीन": (["नमकीन", "नमक"], "Salty snack (नमकीन) or salt (नमक)?"),
    "चाइनीज": (["चीनी"], "Sugar (चीनी) is sometimes written as “Chinese”."),
    "बेस": (["बेसन", "बेस"], "Gram flour (बेसन) can be cut short to “base”."),
    "दाल": (["डाल", "दाल"], "“Add” (डाल) and lentils (दाल) sound the same."),
    "तील": (["तिल"], "Sesame is तिल."),
    "कब": (["कप", "कब"], "“Cup” (कप) is sometimes heard as “when” (कब)."),
    "गी": (["घी"], "Ghee (घी) heard without the h."),
    "आता": (["आटा", "आता"], "Flour (आटा) is often written as “comes” (आता)."),
    "नेट": (["नटमेग", "नेट"], "Nutmeg (नटमेग, जायफल) is often cut short to “net”."),
    "शॉर्ट": (["सौंठ", "शॉर्ट"], "Dry ginger (सौंठ) is often heard as “short”."),
    "तेल": (["तेल", "तिल"], "Oil (तेल) and sesame (तिल) sound alike; check which one is meant."),
}


def _norm(w: str) -> str:
    return w.replace("\u093c", "").strip(".,!?।")


def caption_flags(transcript: dict) -> list[dict]:
    """[{seg, t, text, word, suggestions, reason}] for the caption lines worth a second look."""
    out = []
    segs = (transcript or {}).get("segments", [])
    for i, seg in enumerate(segs):
        words = seg["text"].split()
        for k, w in enumerate(words):
            n = _norm(w)
            if n in CONFUSABLE:
                sugg, why = CONFUSABLE[n]
                out.append({"seg": i, "t": seg["t"], "text": seg["text"], "word": w,
                            "suggestions": [s for s in sugg if s != n] or sugg, "reason": why})
                continue
            # an amount ("आधा कप", "दो चम्मच") followed by nothing we recognise
            unit = units.UNIT_WORDS.get(units._tokens(n)[0] if units._tokens(n) else "")
            if unit and unit not in ("g", "ml") and k + 1 < len(words):
                nxt = [_norm(x).lower() for x in words[k + 1:k + 4]]
                if not any(rules._match(nxt, j) for j in range(len(nxt))) and nxt and nxt[0] not in rules._FILLER \
                        and len(nxt[0]) > 1 and not nxt[0].startswith(("डाल", "ऐड", "मिला", "ले", "हम", "इस", "उस", "और")):
                    out.append({"seg": i, "t": seg["t"], "text": seg["text"], "word": words[k + 1],
                                "suggestions": [], "reason": f"“{w}” is an amount, but the next word isn't an ingredient we know."})
    # one flag per line is enough
    seen, uniq = set(), []
    for f in out:
        if f["seg"] not in seen:
            seen.add(f["seg"])
            uniq.append(f)
    return uniq[:40]


def apply_edits(transcript: dict, edits: list[dict]) -> tuple[dict, int]:
    """Replace caption lines by index. Returns (new transcript, number of lines changed)."""
    segs = [dict(s) for s in transcript.get("segments", [])]
    n = 0
    for e in edits:
        i, text = e.get("seg"), e.get("text")
        if isinstance(i, int) and 0 <= i < len(segs) and isinstance(text, str) and 0 < len(text) <= 500 \
                and text != segs[i]["text"]:
            segs[i]["text"] = text.strip()
            n += 1
    return {**transcript, "segments": segs}, n


# --- 2. three-tap questions ---------------------------------------------------
SIZES = {   # ml for one unit: small / usual / large
    "katori": [100, 150, 200], "mutthi": [30, 50, 70], "chutki": [0.25, 0.4, 0.6], "chammach": [5, 10, 15],
    "glass": [200, 250, 300], "ladle": [40, 60, 80], "cup": [150, 200, 240],
}
SIZE_LABELS = {"chammach": ["Tea spoon", "Dessert spoon", "Big spoon"], "chutki": ["Light pinch", "Pinch", "Big pinch"],
               "mutthi": ["Small hand", "Medium hand", "Big hand"]}
COUNTS = [0.25, 0.5, 1, 2]
_PLURAL = {"tsp": "teaspoons", "tbsp": "tablespoons", "chammach": "spoons", "katori": "katoris", "chutki": "pinches",
           "mutthi": "handfuls", "glass": "glasses"}
HOW_MUCH = [("A pinch", 0.4), ("1 tsp", 5), ("1 tbsp", 15), ("¼ cup", 60)]


def _question(item: dict) -> dict | None:
    unit, ml, dens = item.get("unit"), item.get("unit_ml"), item.get("density")
    if item.get("amount") is not None and ml and not item.get("number_said"):
        return {"type": "count", "q": f"How many {_PLURAL.get(unit, unit + 's')}?",
                "options": [{"label": _frac(c), "value": c} for c in COUNTS]}
    if item.get("amount") is not None and ml and unit in SIZES:
        labels = SIZE_LABELS.get(unit, ["Small", "Usual", "Large"])
        return {"type": "size", "unit": unit, "q": f"How big is your {unit}?",
                "options": [{"label": f"{lab} · {_fmt(v)} ml", "value": v} for lab, v in zip(labels, SIZES[unit])]}
    if item.get("amount") is None and dens:
        name = (item.get("name") or "it").lower()
        q = f"How much is “{item['phrase']}” {name}?" if item.get("phrase") else f"How much {name} goes in?"
        return {"type": "amount", "q": q,
                "options": [{"label": lab, "value": round(v * dens, 2)} for lab, v in HOW_MUCH]}
    return None


def _frac(x: float) -> str:
    return {0.25: "¼", 0.5: "½"}.get(x, f"{x:g}")


def _fmt(x: float) -> str:
    return f"{x:g}"


def add_questions(recipe: dict) -> dict:
    for it in recipe.get("ingredients", []):
        q = _question(it)
        if q:
            it["ask"] = q
    return recipe


# --- 3. typical amounts from published recipes --------------------------------
@lru_cache(maxsize=1)
def _priors() -> dict:
    return json.loads(PRIORS.read_text(encoding="utf-8"))["dishes"]


# words that name a kind of dish, not a dish: "til ke laddoo" must not borrow alsi laddoo's ranges
GENERIC = {"laddu", "laddoo", "ladoo", "ladu", "लड्डू", "लड्डु", "halwa", "हलवा", "roti", "रोटी", "recipe", "रेसिपी"}
MAIN_SHARE = 0.2   # fallback scaling only from an ingredient that is at least 20% of the anchor's weight


def detect_dish(recipe: dict) -> str | None:
    """The dish named in the title by a distinctive word (not just "laddoo") whose main ingredient was found."""
    title = (recipe.get("title") or "").lower()
    keys = {i.get("key") for i in recipe.get("ingredients", [])}
    best, score = None, 0
    for name, d in _priors().items():
        if d["anchor"]["key"] not in keys:
            continue
        if not any(m.lower() in title for m in d["match"] if m.lower() not in GENERIC):
            continue
        s = sum(1 for m in d["match"] if m.lower() in title) + sum(1 for k in d["ranges"] if k in keys) / 10
        if s > score:
            best, score = name, s
    return best


def add_estimates(recipe: dict) -> dict:
    dish = detect_dish(recipe)
    if not dish:
        return recipe
    d = _priors()[dish]
    items = {i.get("key"): i for i in recipe.get("ingredients", [])}
    anchor = items.get(d["anchor"]["key"])
    if anchor and anchor.get("amount") is not None:
        scale = anchor["amount"] / d["anchor"]["per"]
        basis = f"{_round(anchor['amount'])} {anchor['amount_unit']} {get(d['anchor']['key']).en}"
    else:   # main ingredient has no amount: scale from another measured one, at the middle of its usual range
        main = d["anchor"]["per"] * MAIN_SHARE
        known = sorted(((k, items[k]) for k, (lo, hi) in d["ranges"].items()
                        if (lo + hi) / 2 >= main and k in items and items[k].get("amount") is not None),
                       key=lambda kv: -sum(d["ranges"][kv[0]]))
        if not known:          # scaling from a pinch of cardamom or a spoon of ghee is a guess, not an estimate
            return recipe
        k, it = known[0]
        lo, hi = d["ranges"][k]
        scale = it["amount"] / ((lo + hi) / 2)
        basis = f"{_round(it['amount'])} {it['amount_unit']} {get(k).en}"
    recipe["dish"] = d["name"]
    if not 0.25 <= scale <= 4:   # far outside a normal batch: the measured amount or the dish match is off
        return recipe
    for key, (lo, hi) in d["ranges"].items():
        it = items.get(key)
        if it is None or it.get("amount") is not None:
            continue
        ing = get(key)
        unit = "ml" if ing and ing.liquid else "g"
        it["estimate"] = {"low": _round(lo * scale), "high": _round(hi * scale), "unit": unit,
                          "basis": f"usual for {d['name']} with {basis}, from published recipes"}
    return recipe


def _round(x: float) -> float:
    return round(x) if x >= 10 else round(x, 1)
