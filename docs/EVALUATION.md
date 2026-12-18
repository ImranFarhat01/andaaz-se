# How Andaaz Se is evaluated

This page explains where each accuracy number in the README comes from, so you can check it or repeat it.

## 1. Ground truth

The test videos are public Hindi recipe videos on YouTube whose **description lists the measured amounts** (grams, cups or spoons). That description is the ground truth. The cook usually measured with those same cups and spoons while filming.

For every video there is one label file in `data/labels/<clip>.json` with:

- each ingredient from the description, with a canonical name;
- the amount converted to grams or ml with the **same standard sizes the app uses** (`data/units.json`: cup 240 ml, tbsp 15 ml, tsp 5 ml, plus per-ingredient density). Converting both sides the same way means we score what the parser *heard*, not disagreements about how big a cup is;
- `amount: null` for "to taste" items, which count for recall only;
- `split`: `tuning` or `test`.

Rules used when labelling:

| Situation | Rule |
| --- | --- |
| Grams given in the description | Use the grams. |
| A range (40 to 50 g) | Use the middle. |
| Same ingredient used twice (ghee to roast and ghee to bind) | Label the total. |
| Two recipes in one video | Each ingredient labelled once, as the total over both recipes. |
| Garnish with no amount | `amount: null`. |
| Count of pieces (2 tomatoes) | Pieces × the typical piece weight in `andaaz/ingredients.py`. |

Videos are referenced by link only. Captions are not stored in the repo; download them with yt-dlp from the link in each label file.

## 2. Tuning set and held-out test set

- **Tuning set (3 clips):** the parser was developed while looking at these. Numbers on them are training numbers.
- **Held-out test set (6 clips so far):** labelled and scored **before** any change made because of them. After a held-out clip is scored, its failures may guide fixes, but those fixes are then judged on *new* clips. The README says when a number is no longer fully held-out.

## 3. Metrics

| Metric | Meaning |
| --- | --- |
| Recall | Share of labelled ingredients the app found. |
| Precision | Share of the app's ingredients that are in the label. Extra items the cook mentions but the description leaves out (onion, garlic) count against us. |
| Amount coverage | Share of labelled amounts for which the app produced any number. |
| Median error | Median of \|app − truth\| ÷ truth over ingredients where both have a number. |
| Within ±25% | Share of those amounts within 25% of the truth. |
| Error by confidence | The same error split by the app's high, medium and low label. Low should mean worse. |

Scoring is plain code in `andaaz/eval.py` and is itself unit-tested (`tests/test_eval.py`).

## 4. What each part adds (ablation)

`python -m andaaz.ablation --captions DIR` switches one part off at a time and re-scores every clip. Numbers as of 18 Dec 2026:

**Tuning set (3 clips)**

| Variant | Recall | Precision | Coverage | Median error | Within ±25% |
| --- | --- | --- | --- | --- | --- |
| Full parser (what the app runs) | 100% | 83% | 63% | 0% | 92% |
| − joining words across caption line breaks | 100% | 80% | 53% | 0% | 60% |
| − skipping alternatives and negations ("या बिना", "नहीं") | 100% | 71% | 63% | 0% | 92% |
| − taking a later, more specific mention | 100% | 83% | 37% | 0% | 100% |
| + typical amounts from published recipes | 100% | 83% | 95% | 1% | 61% |

**Held-out test set (6 clips; clips 6 and 7 guided the 18 Dec fixes, clips 8 and 9 were scored after them)**

| Variant | Recall | Precision | Coverage | Median error | Within ±25% |
| --- | --- | --- | --- | --- | --- |
| Full parser (what the app runs) | 75% | 74% | 35% | 0% | 64% |
| − joining words across caption line breaks | 73% | 73% | 27% | 33% | 47% |
| − skipping alternatives and negations | 75% | 71% | 35% | 0% | 64% |
| − taking a later, more specific mention | 75% | 74% | 30% | 0% | 67% |
| + typical amounts from published recipes | 75% | 74% | 38% | 0% | 67% |

What this shows:

- **Joining caption lines** matters most: auto-captions break "दो" | "कप दूध" across lines, and without joining, a third of the correct amounts are lost.
- **Skipping alternatives** protects precision ("मलाई वाली या बिना मलाई वाली" otherwise adds cream).
- **Taking the later, more specific mention** raises coverage a lot. On the tuning set it also lets in one wrong amount, which is why "within ±25%" is slightly higher without it.
- **Typical amounts** fill many gaps, but they are estimates: coverage jumps, accuracy of the filled numbers is lower. The app therefore never shows them as measured amounts, only as "usually 60 to 100 g" next to a three-tap question.

## 5. Known limits

- **Fixed 18 Dec: typical amounts picked the wrong dish.** On held-out clip 6 (til ke laddoo) no til-laddoo range exists, so the app matched "alsi ke laddoo" and scaled from 1 tbsp ghee: it suggested jaggery 22–38 g, while the description says about 210 g. Now a dish must be named by a distinctive word (not just "laddoo"), its main ingredient must be found, ranges scale only from a main ingredient, and only for a normal batch size (0.25× to 4×).
- **Fixed 18 Dec: grams said next to cups.** Clip 7 says "आधा कप तिल, वजन में 80 ग्राम". A weight stated inside the amount or right after the name (with वजन/लगभग/यानी) now wins over the cup.
- **One amount for a group.** Clip 9 (plum cake) says "ये सारी चीजें 1/4 कप" for several dried fruits at once; the parser can't give each fruit that amount yet.
- **Bakery and imported ingredients** (tutti frutti, cranberries, blueberries, brown sugar, vanilla essence, orange juice) are not in the dictionary yet.
- Nine labelled clips is small. Each new held-out clip moves the numbers by several points.
- YouTube auto-captions mishear words ("हेल्दी" → "हल्दी"). The app flags these for the user to fix, but scoring uses the raw captions.
- When a cook says a spoon with no number ("छोटी चम्मच हींग"), the app assumes one and marks it low confidence. Clip 5 shows this is often a ¼ or ½ spoon.
- Descriptions are written after filming and are sometimes rounder than what was actually added.
