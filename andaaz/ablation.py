"""Ablation: how much each part of the parser adds, on the labelled clips.

    python -m andaaz.ablation --captions DIR          # DIR holds <clip>.hi.vtt for each data/labels/<clip>.json
    python -m andaaz.ablation --captions DIR --json data/eval_summary.json

Captions are not in the repo (they are the creators' content); download them with yt-dlp
from the links in each label file. Each variant switches one part off and re-scores.
"""
from __future__ import annotations

import argparse
import json
from contextlib import contextmanager
from pathlib import Path

from . import assist, rules
from .captions import parse_captions
from .eval import LABELS, score_clip, summarize
from .fusion import finalize


@contextmanager
def _patched(obj, name, value):
    old = getattr(obj, name)
    setattr(obj, name, value)
    try:
        yield
    finally:
        setattr(obj, name, old)


def _per_line(transcript: dict) -> dict:
    """Each caption line on its own (no joining across line breaks); first mention of each ingredient wins."""
    seen: dict[str, dict] = {}
    for seg in transcript.get("segments", []):
        for it in rules.extract({"segments": [seg]})["ingredients"]:
            if it["name"] not in seen or (not seen[it["name"]]["phrase"] and it["phrase"]):
                seen[it["name"]] = it
    return {"title": None, "servings": None, "ingredients": sorted(seen.values(), key=lambda x: x["t"]), "steps": []}


def _with_estimates(recipe: dict, title: str) -> dict:
    recipe["title"] = title
    assist.add_estimates(recipe)
    for it in recipe["ingredients"]:
        e = it.get("estimate")
        if e and it.get("amount") is None:
            it["amount"] = (e["low"] + e["high"]) / 2
    return recipe


VARIANTS = {
    "full": "Full parser (what the app runs)",
    "no_join": "− joining words across caption line breaks",
    "no_alternatives": "− skipping alternatives and negations (“या बिना”, “नहीं”)",
    "no_upgrade": "− taking a later, more specific mention (first mention only)",
    "plus_estimates": "+ typical amounts from published recipes for unsaid amounts",
}


def run_variant(name: str, transcript: dict, title: str) -> dict:
    if name == "no_join":
        return finalize(_per_line(transcript), None)
    if name == "no_alternatives":
        with _patched(rules, "ALT_MARKERS", set()):
            return finalize(rules.extract(transcript), None)
    if name == "no_upgrade":
        with _patched(rules, "_score", lambda phrase: 0):
            return finalize(rules.extract(transcript), None)
    recipe = finalize(rules.extract(transcript), None)
    return _with_estimates(recipe, title) if name == "plus_estimates" else recipe


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--captions", type=Path, required=True)
    ap.add_argument("--labels", type=Path, default=LABELS)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    clips = []
    for lf in sorted(a.labels.glob("*.json")):
        label = json.loads(lf.read_text(encoding="utf-8"))
        vtt = a.captions / f"{label.get('clip') or lf.stem}.hi.vtt"
        if label.get("example") or not vtt.exists():
            continue
        clips.append((label, parse_captions(vtt)))
    if not clips:
        raise SystemExit(f"no caption files in {a.captions} matching data/labels/*.json")
    out = {"variants": {}, "clips": {"tuning": [], "test": []}}
    for label, _ in clips:
        out["clips"]["test" if label.get("split") == "test" else "tuning"].append(
            {"clip": label["clip"], "title": label.get("title"), "url": label.get("url")})
    keys = ["recall_pct", "precision_pct", "amount_coverage_pct", "median_abs_err_pct", "within_25pct"]
    print(f"{'variant':<64} {'split':<7} " + " ".join(f"{k.split('_')[0]:>9}" for k in keys))
    for name, desc in VARIANTS.items():
        out["variants"][name] = {"label": desc}
        for split in ("tuning", "test"):
            rows = [score_clip(lab, run_variant(name, tr, lab.get("title") or ""))
                    for lab, tr in clips if (lab.get("split") == "test") == (split == "test")]
            if not rows:
                continue
            s = summarize(rows)
            out["variants"][name][split] = {k: s[k] for k in keys} | {"clips": s["clips"]}
            print(f"{desc[:64]:<64} {split:<7} " + " ".join(f"{s[k] if s[k] is not None else '-':>9}" for k in keys))
    if a.json:
        if a.json.exists():                       # keep the written-recipe check from andaaz.corpus_eval
            old = json.loads(a.json.read_text(encoding="utf-8"))
            if "corpus" in old:
                out["corpus"] = old["corpus"]
        a.json.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"saved {a.json}")


if __name__ == "__main__":
    main()
