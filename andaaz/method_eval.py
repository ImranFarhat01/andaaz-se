"""Check the readable steps on written Hindi recipes we never tuned on.

    python -m andaaz.method_eval IndianFoodDataset.csv [--split dev|test]

Each recipe's Hindi method (Archana's Kitchen, CC BY 4.0) is fed in as if it were
captions. The cooking actions in our English steps (heat, add, roast/fry, boil,
knead, mix, cover, cook, serve, turn off) are compared with the actions in the
dataset's own English translation of the same method. Same md5(URL) split as
corpus_eval; only recipes whose translation is really English are used.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import re
from collections import Counter

from .method import build_method

ACTIONS = {"heat": r"\bheat\b", "add": r"\badd", "roast/fry": r"\broast|\bsaut[eé]|\bfry|\bfried", "boil": r"\bboil",
           "knead": r"\bknead", "mix": r"\bmix|\bstir in|\bcombine", "cover": r"\bcover", "cook": r"\bcook|\bsimmer",
           "serve": r"\bserve", "off": r"turn off|switch off"}
DEVA = re.compile("[\u0900-\u097f]")


def evaluate(path: str, which: str = "test") -> dict:
    csv.field_size_limit(10**8)
    half = 1 if which == "test" else 0
    tp, fp, fn, steps_n, sents = Counter(), Counter(), Counter(), 0, 0
    rows = [r for r in csv.DictReader(open(path, encoding="utf-8-sig"))
            if DEVA.search(r["Instructions"]) and not DEVA.search(r["TranslatedInstructions"])
            and int(hashlib.md5(r["URL"].encode()).hexdigest(), 16) % 2 == half]
    for r in rows:
        hi = [s.strip() for s in re.split(r"[।.]\s*", r["Instructions"]) if len(s.strip()) > 3]
        tr = {"segments": [{"t": k * 10.0, "end": k * 10.0 + 8, "text": s + "।"} for k, s in enumerate(hi)]}
        steps = build_method(tr, {"ingredients": []})
        sents += len(hi)
        steps_n += len(steps)
        ours = {a for s in steps for a, p in ACTIONS.items() if re.search(p, s["en"], re.I)}
        ref = {a for a, p in ACTIONS.items() if re.search(p, r["TranslatedInstructions"], re.I)}
        tp.update(ours & ref)
        fp.update(ours - ref)
        fn.update(ref - ours)
    t, f, n = sum(tp.values()), sum(fp.values()), sum(fn.values())
    return {"split": which, "recipes": len(rows), "sentences": sents, "steps": steps_n,
            "action_precision_pct": round(100 * t / max(t + f, 1), 1), "action_recall_pct": round(100 * t / max(t + n, 1), 1)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--split", default="test", choices=["dev", "test"])
    print(evaluate(**{"path": ap.parse_args().csv, "which": ap.parse_args().split}))
