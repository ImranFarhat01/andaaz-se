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
| Full parser (what the app runs) | 100% | 77% | 63% | 0% | 92% |
| − joining words across caption line breaks | 100% | 77% | 53% | 0% | 60% |
| − skipping alternatives and negations | 100% | 62% | 63% | 0% | 92% |
| − taking a later, more specific mention | 100% | 77% | 37% | 0% | 100% |
| + typical amounts from published recipes | 100% | 77% | 95% | 1% | 61% |

**Videos 4 to 9 (6 clips; after the 18 Dec generalisation work none of them is fully held-out any more, see section 6)**

| Variant | Recall | Precision | Coverage | Median error | Within ±25% |
| --- | --- | --- | --- | --- | --- |
| Full parser (what the app runs) | 92% | 76% | 52% | 0% | 73% |
| − joining words across caption line breaks | 90% | 72% | 31% | 5% | 64% |
| − skipping alternatives and negations | 93% | 72% | 52% | 0% | 73% |
| − taking a later, more specific mention | 92% | 76% | 47% | 0% | 73% |
| + typical amounts from published recipes | 92% | 76% | 52% | 0% | 73% |

What this shows:

- **Joining caption lines** matters most: auto-captions break "दो" | "कप दूध" across lines, and without joining, a third of the correct amounts are lost.
- **Skipping alternatives** protects precision ("मलाई वाली या बिना मलाई वाली" otherwise adds cream).
- **Taking the later, more specific mention** raises coverage a lot. On the tuning set it also lets in one wrong amount, which is why "within ±25%" is slightly higher without it.
- **Typical amounts** fill many gaps, but they are estimates: coverage jumps, accuracy of the filled numbers is lower. The app therefore never shows them as measured amounts, only as "usually 60 to 100 g" next to a three-tap question.

## 5. Known limits

- **Fixed 18 Dec: typical amounts picked the wrong dish.** On held-out clip 6 (til ke laddoo) no til-laddoo range exists, so the app matched "alsi ke laddoo" and scaled from 1 tbsp ghee: it suggested jaggery 22–38 g, while the description says about 210 g. Now a dish must be named by a distinctive word (not just "laddoo"), its main ingredient must be found, ranges scale only from a main ingredient, and only for a normal batch size (0.25× to 4×).
- **Fixed 18 Dec: grams said next to cups.** Clip 7 says "आधा कप तिल, वजन में 80 ग्राम". A weight stated inside the amount or right after the name (with वजन/लगभग/यानी) now wins over the cup.
- **Fixed 18 Dec: one amount for a group.** "ये सारी चीजें 1/4 कप", "दोनों आधा आधा कप": the amount now goes to every ingredient named since the last measured one that has no amount of its own.
- **Fixed 18 Dec: amounts added in parts.** "आधा कप दूध … बाकी का दूध 1/4 कप" is now ¾ cup. Parts are only added when a word says so (बाकी, और लगेगा, extra, दोबारा); saying the same amount twice is not doubled.
- Nine labelled clips is small. Each new held-out clip moves the numbers by several points.
- YouTube auto-captions mishear words ("हेल्दी" → "हल्दी"). The app flags these for the user to fix, but scoring uses the raw captions.
- When a cook says a spoon with no number ("छोटी चम्मच हींग"), the app assumes one and marks it low confidence. Clip 5 shows this is often a ¼ or ½ spoon.
- Descriptions are written after filming and are sometimes rounder than what was actually added.

## 6. Generalisation check on 13,865 written Hindi ingredient lines (18 Dec)

Nine videos are too few to show the parser generalises, and every fix risks fitting the videos we have seen. So we added a second, much larger check that we never tune on.

**Data.** The "6000+ Indian Food Recipes" dataset (Archana's Kitchen, CC BY 4.0, [Mendeley Data](https://data.mendeley.com/datasets/xsphgmmh7b)) has 1,206 recipes whose ingredient list is written in Hindi, each with a machine English translation. That is 13,865 real Hindi lines written by people ("1/2 छोटा चमच्च जीरा", "2 बड़े चम्मच सफ़ेद उरद दाल"). The CSV is not stored in this repository.

**Split.** Recipes are split in two by a hash of their URL. The **dev** half was used to find missing words and spellings (`--missing` lists the most common unrecognised lines and refuses to run on the test half). The **test** half is only scored.

**Checks**, for lines where the Hindi and English lists line up one to one:
- *recognised*: the parser found an ingredient in the line;
- *same as English*: it is the ingredient the English line names (both mapped through our lexicon);
- *amount*: the same number and unit family (tsp, tbsp, cup, g, kg, ml, l) as the English line.

| Test half (7,244 lines, never inspected) | Recognised | Same as English | Same number and unit |
| --- | --- | --- | --- |
| Before (parser as of clip 9) | 83.6% | 96.0% | 30.1% |
| After | 98.4% | 97.5% | 95.1% |

The dev half moved the same way (83.5% → 99.0%, 34.1% → 95.7%), so the gains are not specific to the lines we looked at.

**What changed, all general rules rather than per-video patches:**
- **Spelling-proof Hindi.** Ingredient names are compared after folding spelling variants: long and short vowels, chandrabindu and anusvara, nasal clusters (निम्बू = नींबू), ya-glides (इलाइची = इलायची) and the oblique ending (धनिये = धनिया).
- **Spelling-proof spoons.** Any spelling of chammach or spoon (चम्मच, चमच्च, चमच, स्पून) plus a size word before it, in any gender or number (छोटा, छोटी, छोटे, बड़ा, बड़े, टेबल, टी), becomes tsp or tbsp, also across a caption line break.
- **Numbers.** "2-1/2" is 2½ and "2-3" is 2.5 (the middle). "आधा आधा कप" is ½ cup each.
- **Words between amount and name.** Describing words like सफ़ेद, काली, सूखी, साबुत, कटा, ओलिव may sit between the amount and the ingredient.
- **A larger lexicon.** 223 ingredients and 1,375 names (Hindi, Hinglish, English, and English written in Devanagari). Every new density names its source: cup and piece weights from the Indian Nutrient Databank's `Units.xlsx` (which cites USDA FoodData Central and two Indian cooking manuals), USDA FoodData Central, or "estimate" where no direct source was found. See `data/lexicon.json`.
- **Optional extras** ("आप चाहें तो काजू मिला सकते हैं") are not listed as ingredients, and a group word ("ड्राई फ्रूट्स") is dropped when its members are named.

**Honest caveats.**
- These are written lists, not speech. Speech is still judged on the videos.
- The English side is a machine translation and is parsed by a small rule-based reader, so a few "disagreements" are translation errors.
- Videos 6 to 9 showed some of the gaps (bakery items, group amounts, amounts in parts), so they are **no longer held-out**. The next held-out number comes from fresh videos, 10 onward.

Run it yourself:

```bash
python -m andaaz.corpus_eval IndianFoodDataset.csv                 # test half
python -m andaaz.corpus_eval IndianFoodDataset.csv --split dev --missing 60
python -m andaaz.corpus_eval IndianFoodDataset.csv --json data/eval_summary.json
```

## 7. More general rules from a new video (19 Dec)

A Masala Kitchen idiyappam video run on the user's laptop showed amounts the parser skipped. Each fix is a general rule, checked on the corpus and all clips, not a rule for that video:

- Who added it and hedges may sit between the amount and the name: "1/4 कटोरी **मैंने** मूंगफली", "एक टेबल स्पून **भर के बल्कि उससे भी थोड़ा ज्यादा मैंने** सांभर मसाला". Filler words no longer use up the 8-word window (hard cap 14 tokens).
- "1 इंच का टुकड़ा अदरक" and "टुकड़े" (any spelling) count as pieces.
- A weight word with no number ("ग्राम") gives no amount (it used to read as 1 g).
- A bare "धनिया" measured in spoons is coriander powder; "हरा धनिया" or a handful stays leaves.

Effect: videos 4–9 coverage 49→52%, within ±25% 71→73%; corpus dev amount match 95.7→95.9%, test 95.0→95.1%. Recall and precision unchanged.

## 8. Readable steps on 366 written Hindi recipes (20 Dec)

Every step now has a readable version built from what the step contains (action, ingredients with grams, heat, time, "until" cue), in Hindi and English, with the cook's own words kept underneath. To check that this works beyond our videos, `python -m andaaz.method_eval IndianFoodDataset.csv --split test` feeds each Archana's Kitchen Hindi method in as captions and compares the cooking actions in our steps with the dataset's own English translation.

| Split | Recipes | Sentences | Readable steps | Action precision | Action recall |
| --- | --- | --- | --- | --- | --- |
| Dev (used to add परोसें, गूंधें, उबलने) | 328 | 4,133 | 1,710 | 92.7% | 94.0% |
| Test (only scored) | 366 | 4,421 | 1,871 | 92.9% | 94.8% |

"Roast" and "fry" count as one action, because translations use them interchangeably for भूनना. Lines that are only YouTube requests (subscribe, bell icon, share) are never steps.

Repeated steps with nothing new ("इसे तलें" five times) are merged into one, with the cook's words joined. "इसे" becomes the dish name when the cook says a word from the video title ("ठेकुआ को तलें"). Dropping a little dough into the oil to check its heat is written as that check, not as "add oil". These changes left the numbers above unchanged.
