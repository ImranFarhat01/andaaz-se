"""The written-recipe check, on a two-recipe CSV in the same shape as the Archana's Kitchen dataset."""
import csv

from andaaz import corpus_eval as ce


def test_english_amounts():
    assert ce._en_amount("2-1 / 2 cups rice - cooked") == (2.5, "cup")
    assert ce._en_amount("1/2 teaspoon cumin seeds") == (0.5, "tsp")
    assert ce._en_amount("salt - as per taste") == (None, None)


def test_evaluate_scores_both_halves(tmp_path):
    f = tmp_path / "r.csv"
    rows = [{"URL": f"https://example.com/{n}", "Ingredients": "1 छोटा चमच्च जीरा,2 बड़े चम्मच घी,नमक - स्वाद अनुसार",
             "TranslatedIngredients": "1 teaspoon cumin seeds,2 tablespoons ghee,salt - as per taste"} for n in range(6)]
    with open(f, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    total = 0
    for split in ("dev", "test"):
        r = ce.evaluate(f, split)
        total += r["lines"]
        if r["lines"]:
            assert r["found_pct"] == 100 and r["amount_match_pct"] == 100
    assert total == 18
