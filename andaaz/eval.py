"""Score predicted recipes against hand labels.

    python -m andaaz.eval                      # all labels in data/labels, fused recipes in out/
    python -m andaaz.eval --mode speech        # score the speech-only ablation
    python -m andaaz.eval --json results.json  # also save numbers

Label file data/labels/<clip>.json (clip = video file name without extension):
{"clip": "gajar_halwa_mummy", "group": "home" | "youtube_measured" | "youtube_andaaz",
 "ingredients": [{"name": "gajar", "amount": 1000, "unit": "g", "t": 12}, {"name": "namak", "amount": null, "t": 30}]}
amount may be null for "to taste" items (counted for recall only).
"""
from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

from .ingredients import lookup_ingredient

LABELS = Path(__file__).resolve().parent.parent / "data" / "labels"


# forms of one ingredient that a recipe treats as the same thing
SAME = {"cardamom_powder": "cardamom"}


def _key(name: str) -> str:
    ing = lookup_ingredient(name or "")
    k = ing.key if ing else (name or "").strip().lower()
    return SAME.get(k, k)


def score_clip(label: dict, recipe: dict) -> dict:
    truth = {}
    for i in label["ingredients"]:
        truth.setdefault(_key(i["name"]), i)
    pred = {}
    for i in recipe["ingredients"]:
        k = i.get("key") or _key(i.get("name", ""))
        pred.setdefault(SAME.get(k, k), i)
    matched = [k for k in truth if k in pred]
    errs, ts_hits, by_conf = [], [], {"high": [], "medium": [], "low": []}
    n_true_amt = sum(1 for k in truth if truth[k].get("amount"))
    for k in matched:
        t, p = truth[k], pred[k]
        if t.get("t") is not None and p.get("t") is not None:
            ts_hits.append(abs(float(t["t"]) - float(p["t"])) <= 10)
        if t.get("amount") and p.get("amount") is not None:
            e = abs(p["amount"] - t["amount"]) / t["amount"]
            errs.append(e)
            by_conf.setdefault(p.get("confidence", "low"), []).append(e)
    return {
        "clip": label.get("clip"), "group": label.get("group"),
        "n_true": len(truth), "n_pred": len(pred), "n_match": len(matched), "n_true_amount": n_true_amt,
        "missed": sorted(set(truth) - set(pred)), "extra": sorted(set(pred) - set(truth)),
        "errors": errs, "ts_hits": ts_hits, "by_conf": by_conf,
    }


def summarize(rows: list[dict]) -> dict:
    n_true = sum(r["n_true"] for r in rows)
    n_pred = sum(r["n_pred"] for r in rows)
    n_match = sum(r["n_match"] for r in rows)
    errs = [e for r in rows for e in r["errors"]]
    hits = [h for r in rows for h in r["ts_hits"]]
    conf = {c: [e for r in rows for e in r["by_conf"].get(c, [])] for c in ("high", "medium", "low")}
    pct = lambda x: None if x is None else round(100 * x, 1)
    return {
        "clips": len(rows),
        "recall_pct": pct(n_match / n_true if n_true else None),
        "precision_pct": pct(n_match / n_pred if n_pred else None),
        "median_abs_err_pct": pct(statistics.median(errs) if errs else None),
        "within_25pct": pct(sum(e <= 0.25 for e in errs) / len(errs) if errs else None),
        "amount_items": len(errs),
        "amount_coverage_pct": pct(len(errs) / sum(r["n_true_amount"] for r in rows) if sum(r["n_true_amount"] for r in rows) else None),
        "timestamp_hit_pct": pct(sum(hits) / len(hits) if hits else None),
        "median_err_by_conf_pct": {c: pct(statistics.median(v)) if v else None for c, v in conf.items()},
        "count_by_conf": {c: len(v) for c, v in conf.items()},
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels", type=Path, default=LABELS)
    ap.add_argument("--out", type=Path, default=Path("out"))
    ap.add_argument("--mode", choices=["fused", "speech", "video"], default="fused")
    ap.add_argument("--engine", choices=["free", "bedrock"], default="free")
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    name = "recipe.json" if a.mode == "fused" else f"recipe_{a.mode}.json"
    rows = []
    for lf in sorted(a.labels.glob("*.json")):
        label = json.loads(lf.read_text(encoding="utf-8"))
        if label.get("example"):
            continue
        clip = label.get("clip") or lf.stem
        rf = a.out / clip / a.engine / name
        if not rf.exists():
            print(f"  skip {clip}: no {rf}")
            continue
        r = score_clip(label, json.loads(rf.read_text(encoding="utf-8")))
        rows.append(r)
        e = f"{100 * statistics.median(r['errors']):.0f}%" if r["errors"] else "-"
        print(f"  {clip:<28} found {r['n_match']}/{r['n_true']}  extra {len(r['extra'])}  median err {e}  missed {r['missed']}")
    if not rows:
        raise SystemExit("no labelled clips with recipes yet: run the pipeline and add data/labels/<clip>.json")
    s = summarize(rows)
    s["mode"] = a.mode
    s["engine"] = a.engine
    print(json.dumps(s, indent=2))
    if a.json:
        a.json.write_text(json.dumps({"summary": s, "clips": rows}, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
