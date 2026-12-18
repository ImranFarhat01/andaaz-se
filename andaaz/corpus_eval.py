"""Generalisation check on recipes we never tuned on: Archana's Kitchen ingredient lists written in Hindi.

The "6000+ Indian Food Recipes" dataset (Archana's Kitchen, CC BY 4.0, Mendeley Data xsphgmmh7b) has about
1,200 recipes whose ingredient list is in Hindi, each with a machine English translation. That gives
~12,000 real Hindi ingredient lines ("1/2 छोटा चमच्च जीरा", "नमक - स्वाद अनुसार") written by people, not by us.

Recipes are split by a hash of their URL into DEV (used to find missing words) and TEST (only ever scored).
For each line where the Hindi and English lists line up, we check:
  - found:  did the parser recognise an ingredient at all?
  - agrees: is it the same ingredient the English line names (both mapped through our lexicon)?
  - amount: same number and unit family (tsp / tbsp / cup / g / ml / piece) as the English line?

    python -m andaaz.corpus_eval IndianFoodDatasetCSV.csv            # TEST split
    python -m andaaz.corpus_eval IndianFoodDatasetCSV.csv --split dev --missing 60
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import re
from pathlib import Path

from . import units
from .ingredients import lookup_ingredient
from .rules import extract

DEVA = re.compile("[\u0900-\u097F]")
EN_UNITS = [("tsp", r"teaspoons?|tsp"), ("tbsp", r"tablespoons?|tbsp"), ("cup", r"cups?|bowls?"),
            ("g", r"grams?|gm|g\b"), ("kg", r"kg|kilos?|kilograms?"), ("ml", r"ml|milliliters?|millilitres?"),
            ("l", r"liters?|litres?")]
FAMILY = {"tsp": "tsp", "tbsp": "tbsp", "cup": "cup", "katori": "cup", "glass": "cup", "g": "g", "kg": "kg",
          "ml": "ml", "l": "l", "chammach": "tbsp", "piece": "piece"}


def split(url: str) -> str:
    return "dev" if int(hashlib.md5(url.encode()).hexdigest(), 16) % 2 == 0 else "test"


def _lines(s: str) -> list[str]:
    return [x.strip() for x in re.split(r",(?![^()]*\))", s or "") if x.strip()]


def _en_amount(line: str) -> tuple[float | None, str | None]:
    t = re.sub(r"(\d)\s*-\s*(\d+\s*/\s*\d+)", r"\1 \2", line.lower())      # "2-1 / 2" -> "2 1/2"
    m = re.match(r"\s*(?:(\d+(?:\.\d+)?)\s+)?(\d+)\s*/\s*(\d+)|\s*(\d+(?:\.\d+)?)", t)
    if not m:
        return None, None
    if m.group(2):
        q = float(m.group(1) or 0) + float(m.group(2)) / float(m.group(3))
    else:
        q = float(m.group(4))
    rest = t[m.end():].strip()
    for fam, pat in EN_UNITS:
        if re.match(rf"({pat})\b", rest):
            return q, fam
    return q, "piece"


def _en_key(line: str) -> str | None:
    name = re.sub(r"^[\d\s/.\-]+", "", line.lower())
    name = re.sub(r"^(teaspoons?|tablespoons?|cups?|grams?|kg|ml|liters?|inch|pinch|sprigs?|cloves?)\b", "", name)
    name = name.split(" - ")[0].split("(")[0].strip(" ,.")
    words = name.split()
    for n in range(len(words), 0, -1):          # longest tail first: "fresh green chillies" -> "green chillies"
        for i in range(0, len(words) - n + 1):
            ing = lookup_ingredient(" ".join(words[i:i + n]), cutoff=0.92)
            if ing:
                return ing.key
    return None


def _hi(line: str) -> tuple[list[str], float | None, str | None]:
    head = line.split(" - ")[0]
    raw = extract({"segments": [{"t": 0.0, "end": 1.0, "text": head}]})
    keys = [i["name"] for i in raw["ingredients"]]
    phrase = raw["ingredients"][0]["phrase"] if raw["ingredients"] else ""
    q, unit = units.parse_quantity(phrase) if phrase else (None, None)
    return keys, q, FAMILY.get(unit or "", unit)


def evaluate(csv_path: Path, which: str = "test", missing: int = 0) -> dict:
    n = found = agree_n = agree = amt_n = amt_ok = 0
    unknown: collections.Counter = collections.Counter()
    with open(csv_path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if not DEVA.search(row.get("Ingredients", "")) or split(row.get("URL", "")) != which:
                continue
            hi, en = _lines(row["Ingredients"]), _lines(row["TranslatedIngredients"])
            if len(hi) != len(en):
                continue
            for h, e in zip(hi, en):
                if "स्वाद" in h and len(h.split(" - ")[0].split()) <= 1:
                    pass
                n += 1
                keys, q, fam = _hi(h)
                ek = _en_key(e)
                if keys:
                    found += 1
                elif missing:
                    unknown[re.sub(r"^[\d\s/.\-]+", "", h.split(" - ")[0]).strip()] += 1
                if ek:
                    agree_n += 1
                    agree += int(ek in keys)
                eq, ef = _en_amount(e)
                if eq is not None and ef in ("tsp", "tbsp", "cup", "g", "kg", "ml", "l"):
                    amt_n += 1
                    amt_ok += int(q is not None and fam == ef and abs(q - eq) < 0.01)
    out = {"split": which, "lines": n,
           "found_pct": round(100 * found / max(n, 1), 1),
           "same_as_english_pct": round(100 * agree / max(agree_n, 1), 1), "lines_with_known_english": agree_n,
           "amount_match_pct": round(100 * amt_ok / max(amt_n, 1), 1), "lines_with_measured_english": amt_n}
    if missing:
        out["most_common_unrecognised"] = unknown.most_common(missing)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", type=Path)
    ap.add_argument("--split", choices=["dev", "test"], default="test")
    ap.add_argument("--missing", type=int, default=0, help="list the N most common unrecognised lines (dev only)")
    ap.add_argument("--json", type=Path, help="merge both splits into this summary file (data/eval_summary.json)")
    a = ap.parse_args()
    if a.missing and a.split == "test":
        raise SystemExit("--missing is for the dev split only; the test split is scored, never inspected")
    if a.json:
        summary = json.loads(a.json.read_text(encoding="utf-8")) if a.json.exists() else {}
        summary["corpus"] = {"source": "Archana's Kitchen Hindi ingredient lists (6000+ Indian Food Recipes, CC BY 4.0)",
                             "dev": evaluate(a.csv, "dev"), "test": evaluate(a.csv, "test")}
        a.json.write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(summary["corpus"], ensure_ascii=False, indent=1))
        return
    print(json.dumps(evaluate(a.csv, a.split, a.missing), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
