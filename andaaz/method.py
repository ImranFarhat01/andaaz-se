"""Turn the timed Hindi transcript into a written, step-by-step method.

Plain code, no model: the cook's own words are cut into clauses, clauses that
are cooking instructions are kept (an action verb, not a tip or an alternative),
and nearby clauses are joined into steps. Each step keeps its timestamp.

Two versions of every step:
  hi  the cook's words, lightly cleaned (fillers like "तो यहां पे" removed)
  en  built from what the step contains: actions, ingredients (with the measured
      amounts from the recipe), heat, time and "until" cues. Rule-based, so it is
      plain and short rather than literary.

On AWS the English can instead come from Amazon Translate or a Bedrock model
(ANDAAZ_TRANSLATE=translate|bedrock); the rule-based text stays the fallback.
"""
from __future__ import annotations

import os
import re
import unicodedata

from . import rules, units
from .ingredients import get

# --- clause boundaries -------------------------------------------------------
# a clause ends after one of these verb forms (unless an auxiliary follows)...
_END = {"दें", "दे", "देंगे", "दीजिए", "दिया", "लें", "ले", "लेंगे", "लीजिए", "लिया", "करें", "करे", "करेंगे", "कीजिए",
        "पकाए", "पकाएं", "पकाएँ", "पकाएंगे", "डालें", "डाले", "डालेंगे", "मिलाएं", "मिलाएंगे", "चलाएं", "भूनें", "निकालें",
        "रखें", "है", "हैं", "था", "थे", "थी", "होगा", "जाएगा", "जाएंगे", "लगेगा"}
_AUX = {"है", "हैं", "था", "थे", "थी", "ना", "जाता", "जाती", "जाएगा", "जाएंगे", "रहें", "रहना", "देंगे", "दें", "दे",
        "दीजिए", "लेंगे", "लें", "लेना", "होगा", "होती", "होता"}
# ...and a new one starts before these discourse words
_START = {"तो", "अब", "फिर"}

# --- what makes a clause an instruction -------------------------------------
# word prefix -> action (order of this table = order in the English sentence)
_ACTIONS = [
    ("heat", ("गरम", "गर्म", "हीट")),
    ("add", ("डाल", "ऐड", "एड")),
    ("roast", ("भून", "भुन", "रोस्ट", "सेंक", "सेक")),
    ("fry", ("तल", "फ्राई")),
    ("boil", ("उबाल", "उबल")),
    ("mash", ("मैश", "मसल")),
    ("knead", ("गूंथ", "गूँथ", "गुंथ", "गूंध", "गूँध", "गुंध")),
    ("roll", ("बेल",)),
    ("shape", ("बांध", "बाँध")),
    ("mix", ("मिला", "मिक्स")),
    ("cover", ("ढक", "कवर")),
    ("cook", ("पका", "पकने", "पकाने")),
    ("stir", ("चला",)),
    ("cool", ("ठंडा",)),
    ("off", ("बंद",)),
    ("serve", ("सर्व", "परोस")),
]
_NOT_ACTION = {"ढक्कन", "भुना", "भुनी", "सेकंड", "सेकेंड", "तलवार", "मतलब", "मिलते", "मिलती", "मिलता", "मिले", "मिलेगा", "बेलन",
               "पकाया", "पकाते", "बंदा"}
# clauses that are tips, options or negations, not steps
_SKIP = {"अगर", "चाहें", "चाहे", "चाहिए", "जगह", "नहीं", "नही", "मत", "बताया", "बताती", "मार्केट", "शादियों", "होटल्स",
         "लाइक", "सब्सक्राइब", "चैनल", "वीडियो", "कमेंट", "आइकन", "घंटी", "शेयर", "नोटिफिकेशन",
         # "while / when / because / but / careful": explanations around a step, not the step
         "वक्त", "प्रोसेस", "जब", "क्योंकि", "लेकिन", "ध्यान", "चुका", "चुकी", "चुके"}
# these words are actions only when a verb follows ("गरम करेंगे"), not as adjectives ("गर्म तेल")
_NEEDS_VERB = {"heat": ("कर",), "cool": ("कर", "होने")}

# the clause must tell the viewer to do something (imperative / "we will" / "have to")...
_INSTR_END = ("ें", "ेंगे", "िए", "ीजिए", "ाए", "ाएं", "ाएँ")
_INSTR_WORDS = {"दे", "ले", "लो", "डाला", "डाली", "डाले"}
# familiar commands at home ("डालो", "मिलाओ", "गूंध लो"); short words like को / तो / दो are not commands
_FAMILIAR_END = ("ो", "ओ")
_PARTICIPLE = {"हुआ", "हुए", "हुई", "हुवा"}
# ...and not describe, recap or offer an option
_DESCRIBE = {"होती", "होता", "होते", "था", "थी", "थे", "सकते", "सकती", "सकता", "गया", "गई", "गए", "गयी", "देखेंगे",
             "लगता", "लगती", "आएगा", "बनेगा", "बनता"}
_COND = {"अगर", "चाहिए", "चाहें", "चाहे"}

_FILLERS = ["कि", "क्या करना है कि", "क्या करना है", "क्या करेंगे", "जो है", "ऐसे", "जो है वह", "जो है वो", "यहां पे", "यहाँ पे", "यहां पर", "यहाँ पर",
            "तो", "ना", "हमें", "हम", "आपको", "अब", "देखिए", "ये देखिए", "यह देखिए"]
_GRATED = ("घिसा", "घिसी", "घिसे", "कद्दूकस")

_HEAT = [("धीमी", "low"), ("लो", "low"), ("low", "low"), ("मीडियम", "medium"), ("मध्यम", "medium"),
         ("तेज", "high"), ("हाई", "high")]
_UNTIL = [(("सॉफ्ट", "नरम", "मुलायम", "गल"), "until soft"),
          (("सुनहरा", "सुनहरी", "गोल्डन", "ब्राउन"), "until golden"),
          (("गाढ़ा", "गाढा", "ड्राई", "सूख"), "until it thickens"),
          (("खुशबू", "महक", "स्मेल"), "until it smells fragrant"),
          (("मेल्ट", "पिघल"), "until melted")]

_HEATABLE = {"ghee", "oil", "mustard_oil", "butter", "water", "milk"}

GAP = 6.0          # seconds: instruction clauses closer than this join one step
MAX_CLAUSES = 3


def _norm(w: str) -> str:
    # punctuation off: Whisper writes "लेंगे।" and "घी," where captions have none
    return unicodedata.normalize("NFC", w).lower().replace("\u093c", "").strip("।॥,.!?;:\"'")


def _words(transcript: dict) -> list[tuple[str, float]]:
    out = []
    for seg in (transcript or {}).get("segments", []):
        ws = seg["text"].split()
        if not ws:
            continue
        dur = max(float(seg.get("end", seg["t"])) - float(seg["t"]), 0.1)
        out += [(w, round(float(seg["t"]) + dur * k / len(ws), 1)) for k, w in enumerate(ws)]
    return out


def _clauses(words: list[tuple[str, float]]) -> list[list[tuple[str, float]]]:
    out, cur = [], []
    for i, (w, t) in enumerate(words):
        n = _norm(w)
        if n in _START and cur:
            out.append(cur)
            cur = []
        cur.append((w, t))
        nxt = _norm(words[i + 1][0]) if i + 1 < len(words) else ""
        familiar = n == "लो" or (len(n) >= 3 and n.endswith(_FAMILIAR_END))   # "डालो", "मिलाओ", "गूंध लो"
        if (n in _END or familiar or w.endswith(("।", "॥", "?", "!"))) and nxt not in _AUX:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def _actions(norm: list[str]) -> list[str]:
    found = []
    for k, w in enumerate(norm):
        if w in _NOT_ACTION or w.startswith(("सेकंड", "मतलब")):
            continue
        if w.startswith(_GRATED) or (w.startswith("बंद") and "गैस" not in norm and "फ्लेम" not in norm):
            continue
        nxt = norm[k + 1] if k + 1 < len(norm) else ""
        if nxt in _PARTICIPLE:          # "उबले हुए आलू" describes the potato, it isn't a step
            continue
        for act, stems in _ACTIONS:
            if w.startswith(stems) and act not in found:
                if act in _NEEDS_VERB and not nxt.startswith(_NEEDS_VERB[act]):
                    continue
                found.append(act)
    return [a for a, _ in _ACTIONS if a in found]


def _ingredients(norm: list[str]) -> tuple[list[str], dict[str, str]]:
    """Ingredient keys in order, plus {key: alternative} for "काजू या बादाम" (cashews or almonds)."""
    keys, alts, i = [], {}, 0
    while i < len(norm):
        m = rules._match(norm, i)
        if m:
            if i and norm[i - 1] in ("या", "or") and keys:
                alts.setdefault(keys[-1], m[0])
            elif m[0] not in keys:
                keys.append(m[0])
            i += m[1]
        else:
            i += 1
    return keys, alts


def _clean_hi(words: list[str]) -> str:
    s = " " + " ".join(words) + " "
    for f in sorted(_FILLERS, key=len, reverse=True):
        s = s.replace(f" {f} ", " ")
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^(और|फिर|उसके बाद)\s+", "", s)
    return (s[0].upper() + s[1:] + "।") if s else ""


def _minutes(norm: list[str]) -> int | None:
    for k, w in enumerate(norm):
        if w in ("मिनट", "minute", "minutes", "मिनिट") and k:
            n = units._parse_number(norm[k - 1])
            if n:
                return int(n)
    return None


def _amount_text(item: dict) -> str:
    a, u = item.get("amount"), item.get("amount_unit")
    if a is None or not item.get("phrase"):
        return ""
    # same rounding as the ingredient table on the web page
    if u in ("g", "ml") and a >= 1000:
        return f"{round(a / 100) / 10:g} {'kg' if u == 'g' else 'L'}"
    n = round(a / 5) * 5 if a >= 100 else round(a) if a >= 10 else round(a, 1)
    return f"{n:g} {u}"


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def cues(norm: list[str]) -> tuple[str | None, int | None, str | None]:
    """(heat, minutes, "until ...") said in a step: "धीमी आंच", "15 मिनट", "सुनहरा होने तक"."""
    heat = next((h for w in norm for p, h in _HEAT if w.startswith(p) and (w != "लो" or "फ्लेम" in norm or "आंच" in norm)),
                None)
    until = next((u for stems, u in _UNTIL if any(w.startswith(stems) for w in norm)), None)
    return heat, _minutes(norm), until


_UNTIL_HI = {"until soft": "नरम होने तक", "until golden": "सुनहरा होने तक", "until it thickens": "गाढ़ा होने तक",
             "until it smells fragrant": "खुशबू आने तक", "until melted": "पिघलने तक"}
_HEAT_HI = {"low": "धीमी आंच", "medium": "मध्यम आंच", "high": "तेज आंच"}


def hints(norm: list[str]) -> dict:
    """Machine-readable cues for the UI: ⏱ minutes, 🔥 heat, 👀 what to look for."""
    heat, mins, until = cues(norm)
    out = {}
    if mins:
        out["minutes"] = mins
    if heat:
        out["heat"], out["heat_hi"] = heat, _HEAT_HI[heat]
    if until:
        out["look_for"], out["look_for_hi"] = until, _UNTIL_HI[until]
    return out


def english(step: dict, recipe_items: dict[str, dict]) -> str:
    acts, keys, norm = step["actions"], step["ingredients"], step["_norm"]
    grated = set()
    for g, w in enumerate(norm):          # "घिसा हुआ गाजर": the next ingredient named is grated
        if w.startswith(_GRATED):
            for j in range(g + 1, min(g + 5, len(norm))):
                m = rules._match(norm, j)
                if m:
                    grated.add(m[0])
                    break
    names = []
    for k in keys:
        ing = get(k)
        name = ing.en if ing else k
        if k in grated:
            name = "grated " + name
        alt = get(step.get("alts", {}).get(k, "")) if step.get("alts", {}).get(k) else None
        if alt:
            name = f"{name} or {alt.en}"
        amt = step["amounts"].get(k)
        names.append(f"{name} ({amt})" if amt else name)
    heat, mins, until = cues(norm)
    tail = "".join([f" on {heat} heat" if heat else "", f" for {mins} minutes" if mins else "",
                    f" {until}" if until else ""])
    test = _is_oil_test(norm)
    if test and not set(keys) - _HEATABLE:
        return "Drop a little of the mixture into the hot oil to check it is ready."
    out = []
    things = _join(names) if names else ""
    if "heat" in acts:
        fats = [n for n, k in zip(names, keys) if k in _HEATABLE]
        out.append(f"Heat {_join(fats)} in a pan." if fats else "Heat a pan.")
        rest = [n for n, k in zip(names, keys) if k not in _HEATABLE]
        things = _join(rest) if rest else ""
    if "add" in acts and things:
        top = any(w in ("ऊपर", "गार्निश") for w in norm)
        out.append(f"{'Top with' if top else 'Add'} {things}.")
        things = ""
    if "roll" in acts:
        out.append("Roll it out.")
    if ("roast" in acts or "fry" in acts) and things and any(w.startswith("लगा") for w in norm):
        out.append(f"Spread {things} on it.")       # "घी लगाकर सेंको": the ghee is spread, the dish is roasted
        things = ""
    if "roast" in acts or "fry" in acts:
        out.append(f"{'Fry' if 'fry' in acts else 'Roast'} {things or 'it'}{tail}.")
        tail, things = "", ""
    if "boil" in acts:
        out.append(f"Bring {things or 'it'} to a boil{tail}.")
        tail, things = "", ""
    if "mash" in acts:
        out.append(f"Mash {things or 'it'} well.")
        things = ""
    if "knead" in acts:
        out.append(f"Knead {things or 'into a firm dough'}.")
    if "shape" in acts:
        out.append("Shape into laddoos while still warm.")
    if "mix" in acts:
        out.append(f"Mix in {things}." if things else "Mix well.")
        things = ""
    if "cook" in acts or ("cover" in acts and tail):
        out.append(f"{'Cover and cook' if 'cover' in acts else 'Cook'}{tail}.")
        tail = ""
    elif "cover" in acts:
        out.append("Cover the pan.")
    if "stir" in acts:
        out.append("Stir now and then so it doesn't stick.")
    if "cool" in acts:
        out.append("Let it cool.")
    if "off" in acts:
        out.append("Turn off the heat.")
    if "serve" in acts:
        out.append("Serve.")
    if test:
        out.append("Drop in a small piece first to check the fat is hot enough.")
    return " ".join(out)


def _is_oil_test(norm: list[str]) -> bool:
    """"थोड़ा सा डो तेल में डाल के देख लें": dropping a bit in the oil to check its heat, not adding oil."""
    return any(w.startswith("देख") for w in norm) and any(w in ("तेल", "घी") for w in norm) \
        and any(w.startswith(("डाल", "डा")) for w in norm) and any(w.startswith("थोड") for w in norm)


_TITLE_STOP = {"रेसिपी", "कैसे", "बनाते", "बनाएं", "बनाये", "बनाने", "विधि", "तरीका", "आसान", "स्वादिष्ट", "खस्ता", "प्रसाद",
               "पूजा", "का", "की", "के", "है", "में", "वाला", "वाली", "वाले", "और", "बिना", "घर", "पर"}


def _dish_words(title: str) -> set[str]:
    """Devanagari words in the video title that name the dish (not ingredients, not filler)."""
    out = set()
    for w in re.findall(r"[\u0900-\u097f]+", title or ""):
        n = _norm(w)
        if len(n) >= 3 and n not in _TITLE_STOP and not rules._match([n], 0):
            out.add(n)
    return out


def _join_hi(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " और " + names[-1]


def hindi(step: dict) -> str:
    """A clean Hindi instruction from the same parts as the English one (actions, ingredients with
    grams, heat, time, "until" cue), so every video gets readable steps, not only tidy speakers."""
    acts, keys, norm = step["actions"], step["ingredients"], step["_norm"]
    names = []
    for k in keys:
        ing = get(k)
        name = ing.hi if ing else k
        alt_key = step.get("alts", {}).get(k)
        if alt_key and get(alt_key):
            name = f"{name} या {get(alt_key).hi}"
        amt = step["amounts"].get(k)
        names.append(f"{name} ({amt})" if amt else name)
    heat, mins, until = cues(norm)
    tail = "".join([f" {_HEAT_HI[heat]} पर" if heat else "", f" {mins} मिनट" if mins else "",
                    f" {_UNTIL_HI[until]}" if until else ""])
    test = _is_oil_test(norm)
    if test and not set(keys) - _HEATABLE:
        return "तेल जांचने के लिए थोड़ा सा मिश्रण गरम तेल में डालकर देखें।"
    it = f"{step['dish']} को" if step.get("dish") else "इसे"      # "ठेकुआ को तलें", not "इसे तलें"
    out = []
    things = _join_hi(names) if names else ""
    if "heat" in acts:
        fats = [n for n, k in zip(names, keys) if k in _HEATABLE]
        out.append(f"कढ़ाई में {_join_hi(fats)} गरम करें।" if fats else "कढ़ाई गरम करें।")
        rest = [n for n, k in zip(names, keys) if k not in _HEATABLE]
        things = _join_hi(rest) if rest else ""
    if "add" in acts and things:
        top = any(w in ("ऊपर", "गार्निश") for w in norm)
        out.append(f"{'ऊपर से ' if top else ''}{things} डालें।")
        things = ""
    if "roll" in acts:
        out.append("बेल लें।")
    if ("roast" in acts or "fry" in acts) and things and any(w.startswith("लगा") for w in norm):
        out.append(f"{things} लगाएं।")
        things = ""
    if "roast" in acts or "fry" in acts:
        out.append(f"{things + ' को' if things else it}{tail} {'तलें' if 'fry' in acts else 'भूनें'}।")
        tail, things = "", ""
    if "boil" in acts:
        out.append(f"{things + ' को' if things else it}{tail} उबालें।")
        tail, things = "", ""
    if "mash" in acts:
        out.append(f"{things + ' को' if things else it} अच्छी तरह मैश करें।")
        things = ""
    if "knead" in acts:
        out.append(f"{things + ' से' if things else ''} आटा गूंथ लें।".strip())
    if "shape" in acts:
        out.append("गरम रहते ही लड्डू बांध लें।")
    if "mix" in acts:
        out.append(f"{things} मिलाएं।" if things else "अच्छी तरह मिलाएं।")
        things = ""
    if "cook" in acts or ("cover" in acts and tail):
        out.append(f"{'ढककर' if 'cover' in acts else ''}{tail} पकाएं।".strip())
        tail = ""
    elif "cover" in acts:
        out.append("ढक दें।")
    if "stir" in acts:
        out.append("बीच-बीच में चलाते रहें ताकि चिपके नहीं।")
    if "cool" in acts:
        out.append("ठंडा होने दें।")
    if "off" in acts:
        out.append("आंच बंद करें।")
    if "serve" in acts:
        out.append("परोसें।")
    if test:
        out.append("पहले थोड़ा सा डालकर देख लें कि घी/तेल सही गरम है।")
    return " ".join(out)


def build_method(transcript: dict, recipe: dict | None = None) -> list[dict]:
    """[{"t": seconds, "hi": "...", "en": "...", "ingredients": [keys]}] in video order."""
    items = {i.get("key") or i.get("name"): i for i in (recipe or {}).get("ingredients", [])}
    dish = _dish_words((recipe or {}).get("title") or "")
    steps: list[dict] = []
    after_if = skipped = False
    for clause in _clauses(_words(transcript)):
        raw = [w for w, _ in clause]
        norm = [_norm(w) for w in raw]
        was_if, after_if = after_if, any(w in _COND for w in norm)
        joined = " ".join(norm)
        skip = ((was_if and norm[0] == "तो")              # "अगर ... | तो ..." : an option, not a step
                or (skipped and norm[0] in ("और", "या"))   # "... सकते हैं | और ..." continues it
                or any(w in _SKIP or w in _DESCRIBE for w in norm) or "नहीं तो" in joined
                or not (any(w.endswith(_INSTR_END) or w in _INSTR_WORDS or (len(w) >= 3 and w.endswith(_FAMILIAR_END)) for w in norm)
                        or re.search(r"(ना|नी|ने) है|(देते|लेते|डालते|करते) हैं", joined)))
        skipped = skip
        if skip:
            continue
        acts = _actions(norm)
        if not acts:
            continue
        keys, alts = _ingredients(norm)
        hi = _clean_hi(raw)
        if len(hi) < 6:
            continue
        t0, t1 = clause[0][1], clause[-1][1]
        prev = steps[-1] if steps else None
        # "फिर ..." / "अब ..." opens a new step even when the cook speaks quickly
        if prev and t0 - prev["_end"] <= GAP and prev["_n"] < MAX_CLAUSES and norm[0] not in _START:
            prev["hi"] = prev["hi"][:-1] + ", " + hi[0].lower() + hi[1:]
            prev["actions"] = [a for a, _ in _ACTIONS if a in prev["actions"] or a in acts]
            prev["ingredients"] += [k for k in keys if k not in prev["ingredients"]]
            prev["alts"].update(alts)
            prev["_norm"] += norm
            prev["_end"], prev["_n"] = t1, prev["_n"] + 1
            continue
        steps.append({"t": t0, "hi": hi, "actions": acts, "ingredients": keys, "alts": alts, "_norm": norm, "_end": t1, "_n": 1})
    # show each amount once: at the step where it was said, else at the first step naming the ingredient
    used: set[str] = set()
    for s in steps:
        s["amounts"] = {}
    for near in (True, False):
        for s in steps:
            for k in s["ingredients"]:
                it = items.get(k)
                if k in used or not it or not _amount_text(it):
                    continue
                if near and not (it.get("t") is not None and s["t"] - 3 <= it["t"] <= s["_end"] + 3):
                    continue
                s["amounts"][k] = _amount_text(it)
                used.add(k)
    out = []
    # the dish as the cook calls it, if a title word is ever said ("ठेकुआ"): "ठेकुआ को तलें" instead of "इसे तलें"
    main_dish = next((w for st in steps for w in st["_norm"] if w in dish), None)
    recent: list[set[str]] = []      # ingredients added in the last two steps
    for s in steps:
        if "add" in s["actions"]:
            again = set().union(*recent[-2:]) if recent else set()
            s["ingredients"] = [k for k in s["ingredients"] if k not in again]
            recent.append(set(s["ingredients"]))
        else:
            recent.append(set())
        s["dish"] = next((w for w in s["_norm"] if w in dish), None) or main_dish
        en = english(s, items)
        if not en:
            continue
        step = {"n": len(out) + 1, "t": s["t"], "hi": s["hi"], "en": en, "plain_hi": hindi(s),
                "ingredients": s["ingredients"], "hints": hints(s["_norm"]), "_acts": set(s["actions"])}
        prev = out[-1] if out else None
        # the same action again with nothing new ("इसे तलें" five times): one step, the cook's words joined
        if prev and set(step["ingredients"]) <= set(prev["ingredients"]) \
                and (step["plain_hi"] == prev["plain_hi"] or step["_acts"] <= prev["_acts"]) \
                and not _is_oil_test(s["_norm"]):
            prev["hi"] = prev["hi"].rstrip("।") + " … " + step["hi"]
            prev["hints"] = {**step["hints"], **prev["hints"]}
            continue
        out.append(step)
    for st in out:
        st.pop("_acts", None)
    # drop repeats: the same English twice in a row, or a lone "Serve." before the real serving step
    out = [s for k, s in enumerate(out)
           if not (k + 1 < len(out) and (s["en"] == out[k + 1]["en"]
                                         or (s["en"] == "Serve." and "Serve." in out[k + 1]["en"])))]
    serves = [s for s in out if s["en"].endswith("Serve.")]
    for s in serves[:-1]:            # serve once, at the end
        s["en"] = s["en"][: -len("Serve.")].strip()
        s["plain_hi"] = s["plain_hi"].removesuffix("परोसें।").strip()
    out = [s for s in out if s["en"]]
    for k, s in enumerate(out, 1):
        s["n"] = k
    return _translate(out)


def _translate(steps: list[dict]) -> list[dict]:
    """Optional: replace rule-based English with Amazon Translate / Bedrock when enabled on AWS."""
    mode = os.environ.get("ANDAAZ_TRANSLATE", "rules")
    if mode == "rules" or not steps:
        for s in steps:
            s["en_source"] = "rules"
        return steps
    try:
        if mode == "translate":
            from .aws import client
            tr = client("translate")
            for s in steps:
                s["en"] = tr.translate_text(Text=s["hi"], SourceLanguageCode="hi",
                                            TargetLanguageCode="en")["TranslatedText"]
                s["en_source"] = "amazon-translate"
        elif mode == "bedrock":
            from .llm import converse_json
            res = converse_json(
                "Translate each Hindi cooking step into one short, clear English instruction. "
                'Return JSON {"en": [string, ...]} with the same number of items.',
                [{"text": "\n".join(f"{s['n']}. {s['hi']}" for s in steps)}])
            for s, e in zip(steps, res.get("en", [])):
                s["en"], s["en_source"] = e, "bedrock"
    except Exception as e:  # noqa: BLE001  -- AWS not available: keep the rule-based English
        from .log import log
        log("translate_fallback", "WARN", mode=mode, error=type(e).__name__)
        for s in steps:
            s.setdefault("en_source", "rules")
    return steps
