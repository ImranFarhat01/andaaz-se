# Andaaz Se

**Your nani's recipe video, finally with measurements.**

Andaaz Se turns a Hindi home-cooking video into a measured recipe. Every "ek katori", "ek mutthi" and "chutki bhar" becomes grams or ml, with a confidence score and the video timestamp where it happened.

Built for the WeMakeDevs x AWS Winter Hacks hackathon (Dec 17 to 20, 2026).

> Status: Day 1 MVP. A command-line pipeline that runs on AWS. The web app, Step Functions pipeline and Strands agent come on Day 2.

## How it works (Day 1)

Two engines share the same plain-code core (unit conversion, confidence rules, eval):

```
video.mp4
  ├─ ffmpeg → 16 kHz FLAC → Hindi speech to text with timestamps
  ├─ ffmpeg → 480p → S3 → what is visible and when
  └─ ingredient + spoken amount ("दो कटोरी आटा")
        → convert_measure (plain Python + units table) → grams / ml
        → confidence rules (plain Python) → recipe.json (local + S3)
```

| Step | `free` engine (default) | `bedrock` engine |
| --- | --- | --- |
| Speech | Open-source Whisper (faster-whisper), on your laptop now, AWS Lambda container on Day 2 | Amazon Transcribe hi-IN, or Voxtral Small on Amazon Bedrock |
| Vision | Amazon Rekognition Video (labels + on-screen text) | Amazon Nova Lite on Bedrock (reads frames) |
| Recipe | Rule-based Hindi amount parser | One Nova call |

The `free` engine needs no Bedrock access, so it runs on a brand-new AWS Free plan account.

No model does arithmetic. Grams come from `andaaz/units.py`, which is unit-tested, and from `data/units.json`, which you calibrate by weighing your own katori, mutthi and chutki.

**Confidence:** high when speech gives an amount and the video confirms the ingredient; medium when only one source gives the amount; low when the amount is vague ("swaad anusaar") or the sources disagree.

## AWS services used

| Service | What for |
| --- | --- |
| Amazon S3 | Uploads (auto-deleted after 7 days), recipes |
| Amazon Rekognition Video | Ingredients and on-screen amounts seen in the video, with timestamps |
| AWS Lambda (Day 2, container image) | Runs Whisper and the pipeline steps |
| Amazon Bedrock: Nova Lite, Voxtral Small | Optional `bedrock` engine |
| Amazon Transcribe | Optional, for accounts on the Paid plan |

## Demo web app (runs locally, no AWS needed)

```bash
python -m andaaz.server        # open http://localhost:8000 and paste a Hindi recipe video link
```

It fetches only the video's Hindi captions (a few KB), runs the same parser and unit conversion, and shows a recipe card: grams, what was said, confidence, and a ▶ timestamp button that jumps the embedded video to that moment. The API (`POST /api/recipes`, `GET /api/recipes`, `GET /api/recipes/<id>`) is the same one the AWS deployment serves.

## Deploy to AWS (CDK)

`infra/` holds a CDK app (Python): API Gateway HTTP API → Lambda (`andaaz.handlers.api`,
same routes as the local server) → DynamoDB recipe table, a private S3 bucket for clips
(7-day expiry), Rekognition permissions, X-Ray tracing, week-long CloudWatch logs and an
optional budget alert. All services are on the AWS Free plan list. No Docker needed.

```bash
pip install -r infra/requirements.txt && npm install -g aws-cdk
python infra/build_lambda.py          # builds infra/build/api (code + yt-dlp)
cd infra && cdk synth                 # works without an AWS account
aws login && cdk bootstrap && cdk deploy   # prints the Url to open
```

If YouTube blocks requests from Lambda, the page can send the captions file instead
(`POST /api/recipes` with `{"vtt": "..."}`).

## Run it

Needs Python 3.12+, ffmpeg, and AWS credentials (`aws login`).

Default Region is **ap-southeast-2 (Sydney)**, because new AWS Free plan projects from India are pinned there and cannot use cross-Region inference. All default models run In-Region there. Override with environment variables:

| Variable | Default | Notes |
| --- | --- | --- |
| `ANDAAZ_REGION` | `ap-southeast-2` | |
| `ANDAAZ_MODEL_ID` | `amazon.nova-lite-v1:0` | Video + fusion. On a paid account: `global.amazon.nova-2-lite-v1:0` |
| `ANDAAZ_SPEECH` | `auto` | `auto` tries Transcribe, falls back to Bedrock; or `transcribe` / `bedrock` |
| `ANDAAZ_SPEECH_MODEL_ID` | `mistral.voxtral-small-24b-2507` | Bedrock speech model |

Check your account first:

```bash
python -m andaaz.check
```

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pytest -q                          # unit conversion tests, no AWS needed

# fastest first result: YouTube's own Hindi captions, no AWS, no model download
yt-dlp --write-auto-subs --sub-langs hi --skip-download -o clip "https://www.youtube.com/watch?v=VIDEO_ID"
python -m andaaz.pipeline --captions clip.hi.vtt --no-aws

pip install -r requirements-whisper.txt   # optional: local Whisper speech-to-text

python -m andaaz.pipeline path/to/gajar_halwa.mp4            # free engine, uses AWS (S3 + Rekognition)
python -m andaaz.pipeline path/to/gajar_halwa.mp4 --no-aws   # Whisper + rules only, fully offline
python -m andaaz.pipeline path/to/gajar_halwa.mp4 --engine bedrock
```

Whisper model size: `ANDAAZ_WHISPER_MODEL=base` (145 MB), `small` (default, 480 MB) or `medium` (1.5 GB, best Hindi).

Outputs land in `out/<clip>/<engine>/`: `transcript.json`, `video_events.json`, `recipe.json`. Re-run the cheap plain-code part without calling anything again with `--reuse`.

Ablation (speech only, video only):

```bash
python -m andaaz.pipeline clip.mp4 --mode speech --reuse
python -m andaaz.pipeline clip.mp4 --mode video --reuse
```

## Evaluation

Test set: Hindi YouTube recipe videos whose description lists measured amounts (cups, spoons, grams). Those amounts, converted with standard sizes, are the ground truth. Videos are referenced by link and creator, never stored. Put one label file per clip in `data/labels/<clip>.json` (see `data/labels/_example.json`), then:

```bash
python -m andaaz.eval                 # fused, free engine
python -m andaaz.eval --mode speech   # ablation (also what --no-aws runs produce)
python -m andaaz.eval --engine bedrock
```

Metrics: ingredient recall and precision, median absolute % error on amounts, share within ±25%, timestamp hit rate (±10 s), and error by confidence level.

Amount coverage = share of labelled amounts for which a number was produced at all.

| Version | Clips | Recall | Precision | Amount coverage | Median error | Within ±25% |
| --- | --- | --- | --- | --- | --- | --- |
| Day 1 baseline (free engine, YouTube captions + rules) | 1 | 100% | 80% | 50% | 0% | 75% |
| + chammach = tbsp, "छोटी चम्मच", skip alternatives ("या बिना", "की जगह") | 1 | 100% | 89% | 50% | 0% | 100% |

| + 2nd clip (alsi gond laddoo), English units in Devanagari ("टू टेबल स्पून"), flaxseed | 2 | 100% | 88% | 46% | 0% | 83% |

| + 3rd clip (thekua), "करीब / हम इसमें / कुटी हुई" between amount and name, coconut, fennel | 3 | 100% | 83% | 63% | 0% | 92% |

Caveat: the parser was tuned on these same 3 clips, so these are training numbers. New clips added from now on are kept as a held-out test set and reported separately.

**Held-out test set** (parser not tuned on these clips):

| Version | Clips | Recall | Precision | Amount coverage | Median error | Within ±25% |
| --- | --- | --- | --- | --- | --- | --- |
| Day 1 (after tuning on 3 clips) | 1 | 46% | 75% | 15% | 53% | 50% |
| + ~45 more pantry items (oats, makhana, walnuts, spices, millets, vegetables…) | 1 | 85% | 85% | 15% | 53% | 50% |

The dictionary was extended after seeing this clip's misses, so its second row is no longer fully held-out; fresh clips will be used for the next held-out number.

What went wrong on the held-out clip (alsi ke laddu, 13 ingredients): 6 ingredients (oats, walnuts, makhana, black pepper, cinnamon, dry ginger) are not in the ingredient dictionary yet, and the cook mostly names ingredients without saying amounts (they are only in the description). The next fix is a much larger Indian pantry dictionary; held-out numbers will be re-measured on new clips after that.

Known misses on clip 2: auto-captions turn "हेल्दी" into "हल्दी" and "गुड़" into "गोल्ड", so "हाफ केजी गुड़" is lost; the speaker says "वन टेबल स्पून हल्दी" while the description says 1 tsp (counted as a 200% error).

The 4 missing amounts in clip 1 (khoya, cashews, almonds, raisins) are never spoken in this video, only shown. They come out as low confidence, which is correct; filling them is the job of the vision step.

## Built with AI coding tools

- **Claude Code** (Anthropic): helped plan the architecture, wrote the first version of the pipeline, unit conversion code, tests and eval script. All code was reviewed and run by me.

## Credits

- Unit sizes and densities: see `data/units.json` (`_sources`); densities approximated from USDA FoodData Central.
- YouTube captions are fetched with yt-dlp (Unlicense) and used only as a transcript.
- Third-party libraries: boto3 (Apache 2.0), faster-whisper (MIT) running OpenAI Whisper weights (MIT), pytest (MIT), FFmpeg (LGPL/GPL, used as an external tool).

## License

MIT
