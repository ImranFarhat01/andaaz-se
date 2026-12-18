"""Fusion v0: one Nova call merges speech + video into an ingredient list.

The model only names ingredients, quotes the phrase and picks a timestamp.
Grams come from convert_measure, confidence from plain rules below.
Day 2 replaces this single call with a Strands agent using the same tools.
"""
from __future__ import annotations

import json

from .ingredients import lookup_ingredient
from .llm import converse_json
from .units import convert_measure

SYSTEM = """You turn a Hindi home-cooking video into an ingredient list.
You get (1) Hindi speech segments with start seconds (Amazon Transcribe, may have errors) and
(2) visual events from the video frames with seconds. Either may be empty.
Rules:
- One entry per ingredient (if it is clearly added twice in separate steps, list it twice; never add amounts up).
- "phrase": copy the amount words exactly as spoken (Devanagari is fine), e.g. "दो कटोरी", "एक चुटकी", "थोड़ा सा". If no amount was spoken, use the visual vessel and count, e.g. "1 katori". If nothing, "".
- "quantity" and "unit": your reading of the phrase. unit is one of katori, mutthi, chutki, chammach, tsp, tbsp, cup, glass, ladle, g, kg, ml, l, piece, or null.
- Never convert to grams. Never invent amounts.
- "t": second the ingredient is first added (prefer the visual event time; else the speech time).
- "source": "speech", "video" or "both" (both = speech and video agree this ingredient was added within ~20 s).
- "name_hi": Hindi name in Devanagari; "name": common Hinglish name (e.g. "atta", "haldi", "ghee").
Also return short "steps" in English (max 10) and a "title".
Return ONLY JSON: {"title": str, "servings": int|null, "ingredients": [{"name": str, "name_hi": str, "phrase": str,
"quantity": number|null, "unit": str|null, "t": number, "source": str}], "steps": [str]}"""


def _speech_text(transcript: dict | None) -> str:
    if not transcript:
        return "(no speech)"
    return "\n".join(f"[{s['t']}s] {s['text']}" for s in transcript.get("segments", [])) or "(no speech)"


def _video_text(events: list[dict] | None) -> str:
    if not events:
        return "(no video events)"
    return "\n".join(json.dumps(e, ensure_ascii=False) for e in events)


def _number_said(phrase: str) -> bool:
    from . import units
    return any(units._parse_number(t) is not None or t in units.SAWA or t in units.PAUNE
               for t in units._tokens(phrase or ""))


def _unit_ml(unit: str | None) -> float | None:
    from . import units
    return units._UNITS.get("volumes_ml", {}).get(unit) if unit else None


def confidence(item: dict, measure, events: list[dict] | None) -> tuple[str, str]:
    """high: speech gives a unit and video agrees; medium: one source gives the amount;
    low: vague amount, nothing parsed, or the sources disagree."""
    if measure.vague or measure.grams is None:
        return "low", "amount is vague or missing"
    src = item.get("source", "")
    seen = _matching_event(item, events)
    if src == "both" or (src == "speech" and seen):
        if seen and seen.get("vessel") not in (None, "unknown", "none") and measure.unit \
                and seen["vessel"] not in (measure.unit, "chammach") and measure.unit not in ("g", "kg", "ml", "l", "piece"):
            return "low", f"speech says {measure.unit}, video shows {seen['vessel']}"
        return "high", "speech amount confirmed by video"
    return "medium", f"amount from {src or 'one source'} only"


def _matching_event(item: dict, events: list[dict] | None, window: float = 20.0) -> dict | None:
    if not events:
        return None
    ing = lookup_ingredient(item.get("name", "")) or lookup_ingredient(item.get("name_hi", ""))
    for e in events:
        e_ing = lookup_ingredient(e.get("ingredient", ""))
        if ing and e_ing and e_ing.key == ing.key and abs(float(e["t"]) - float(item.get("t", 0))) <= window:
            return e
    return None


def fuse_raw(transcript: dict | None, events: list[dict] | None) -> dict:
    """The single model call. Its output is saved so finalize() can be re-run for free."""
    prompt = f"SPEECH (Hindi):\n{_speech_text(transcript)}\n\nVIDEO EVENTS:\n{_video_text(events)}"
    raw = converse_json(SYSTEM, [{"text": prompt}], max_tokens=4000)
    return raw if isinstance(raw, dict) else {"ingredients": raw}


def finalize(raw: dict, events: list[dict] | None) -> dict:
    """Plain code: canonical names, grams, confidence. Separate so it can be re-run without AWS."""
    items = []
    for it in raw.get("ingredients", []):
        ing = lookup_ingredient(it.get("name", "")) or lookup_ingredient(it.get("name_hi", ""))
        m = convert_measure(it.get("phrase", ""), ing or it.get("name"), it.get("quantity"), it.get("unit"))
        conf, why = confidence(it, m, events)
        items.append({
            "name": ing.en if ing else it.get("name"),
            "key": ing.key if ing else None,
            "name_hi": ing.hi if ing else it.get("name_hi"),
            "phrase": it.get("phrase", ""),
            "quantity": m.quantity, "unit": m.unit,
            "amount": m.grams, "amount_unit": m.out_unit,
            "method": m.method,
            "t": it.get("t"), "source": it.get("source"),
            "confidence": conf, "why": why,
            # for the "ask in three taps" answers, recomputed in the browser
            "number_said": _number_said(it.get("phrase", "")),
            "unit_ml": _unit_ml(m.unit) if m.method in ("volume", "volume*density") else None,
            "density": (1.0 if ing.liquid else ing.density) if ing else None,
        })
        if items[-1]["unit_ml"] and not items[-1]["number_said"] and conf != "low":
            items[-1]["confidence"], items[-1]["why"] = "low", f"{m.unit} said, but not how many"
    return {"title": raw.get("title"), "servings": raw.get("servings"),
            "ingredients": items, "steps": raw.get("steps", [])}
