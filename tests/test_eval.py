"""The accuracy numbers in the README come from andaaz.eval, so the scorer itself is tested."""
import json
from pathlib import Path

from andaaz.eval import LABELS, score_clip, summarize


def test_score_and_summary():
    label = {"clip": "x", "ingredients": [
        {"name": "gajar", "amount": 1000, "unit": "g", "t": 10},
        {"name": "ghee", "amount": 60, "unit": "g", "t": 30},
        {"name": "namak", "amount": None, "t": 40}]}
    pred = {"ingredients": [
        {"key": "carrot", "amount": 1000, "t": 12, "confidence": "high"},
        {"key": "ghee", "amount": 90, "t": 90, "confidence": "low"},
        {"key": "sugar", "amount": 100, "t": 50, "confidence": "medium"}]}
    s = summarize([score_clip(label, pred)])
    assert s["recall_pct"] == 66.7 and s["precision_pct"] == 66.7
    assert s["median_abs_err_pct"] == 25.0 and s["within_25pct"] == 50.0
    assert s["timestamp_hit_pct"] == 50.0 and s["amount_coverage_pct"] == 100.0


def test_label_files_are_valid():
    files = [f for f in Path(LABELS).glob("*.json")]
    assert len(files) >= 4
    for f in files:
        label = json.loads(f.read_text(encoding="utf-8"))
        assert label["ingredients"], f
        for i in label["ingredients"]:
            assert i["name"] and (i.get("amount") is None or i["amount"] > 0), (f, i)
