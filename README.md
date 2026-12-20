<p align="center"><img src="docs/logo/winter-dadi.svg" width="180" alt="Andaaz Se logo: Dadi holding a steaming katora on a winter night, with a question mark over her head, saying andaaz se!"></p>

# Andaaz Se

[![CI](https://github.com/ImranFarhat01/andaaz-se/actions/workflows/ci.yml/badge.svg)](https://github.com/ImranFarhat01/andaaz-se/actions/workflows/ci.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)
![AWS CDK](https://img.shields.io/badge/IaC-AWS%20CDK-orange)
![License MIT](https://img.shields.io/badge/license-MIT-green)

**Your nani's recipe video, finally with measurements.**

Indian home cooks measure *andaaz se*, by eye: "ek katori atta", "ek mutthi chana", "chutki bhar namak". Millions of Hindi recipe videos teach this way, so anyone who tries to follow one is left guessing. Andaaz Se reads a Hindi cooking video and returns a measured recipe: every ingredient in grams or ml, a confidence level, and a ▶ button that jumps to the second it was said, so you can check it yourself.

Built for the WeMakeDevs x AWS Winter Hacks hackathon (Dec 17 to 20, 2026), with winter recipes (gajar halwa, laddoo, thekua) as the test set.

![Andaaz Se recipe card for Kabita's Kitchen gajar halwa: carrot 500 g, ghee 55 g, sugar 100 g, milk 480 ml, each with what was said in Hindi, a confidence badge and a timestamp button](docs/screenshot.png)

## Screenshots

Taken on my laptop with `python -m andaaz.local_lambda` (the real Lambda handler, run locally).

| | |
| --- | --- |
| ![Home page: the Winter Dadi banner, measured Hindi recipes from YouTube with their ingredient counts, and the Recently measured sidebar](docs/screenshots/home.jpg) | ![Watch page for Kabita's Kitchen gajar halwa: the video, and a steps panel where each Hindi step has a timestamp](docs/screenshots/watch-steps.jpg) |
| **Home.** Paste a link, record, upload or type a recipe. | **Watch page.** Every step jumps to the second it was said. |
| ![Ingredient cards: carrot 500 g, ghee 55 g, sugar 100 g, milk 480 ml, each with the Hindi words heard, a confidence badge and a katori or cup size question; cashews and raisins marked not said with a usual range](docs/screenshots/ingredient-cards.jpg) | ![The विधि tab: numbered Hindi steps with grams filled in, the cook's own words under each, time, heat and move-on-when hints, and a Hindi/English switch](docs/screenshots/method-hindi.jpg) |
| **Ingredients.** Grams, the words they came from, and a one-tap question when a size is unclear. | **Method (विधि).** Readable steps in Hindi or English, with the cook's words kept. |

![Accuracy panel: on 7,244 written Hindi ingredient lines never tuned on, 98% recognised, 98% same ingredient as the English line, 95% same number and unit](docs/screenshots/accuracy-corpus.jpg)

<!-- Voice recording screenshot: add docs/screenshots/voice-recording.jpg here when it is taken. -->

## What makes it different

- **Built for Hindi kitchens.** It understands Hindi, Hinglish and English said in Devanagari ("टू टेबल स्पून"), feminine and masculine spoon forms, "सवा / पौने", and skips alternatives ("घी या बिना घी").
- **Grams you can trust.** No language model does arithmetic. A tested Python function and a sourced units table (`data/units.json`) turn katori, mutthi, chutki, chammach and cups into grams using per-ingredient densities.
- **No captions? Just talk.** Record a video in the browser, press **Voice only** to record just your voice, or upload a video or audio file (mp3, m4a, wav, WhatsApp `.opus` voice notes). You can also type or paste the recipe in Hindi, the way you'd say it. Open-source Whisper turns the Hindi speech into text on your own computer (Amazon Transcribe hi-IN when deployed). Recordings play back from your browser with the same ▶ links.
- **A readable recipe, in Hindi or English.** The cook's words become clean numbered steps ("घी, नमक (0.5 g) और आटा (160 g) डालें। आटा गूंथ लें।"), with repeats merged, the dish named ("ठेकुआ को तलें") and the cook's own words kept under each step. An English switch fills in the measured amounts. On 366 unseen written Hindi recipes, the step actions match the English translation with 93% precision and 95% recall (`python -m andaaz.method_eval`).
- **Save it, share it, organise it.** Download any recipe as a PDF, copy it, scale it ×½ to ×4, and use the ⋮ menu on any card (home, up-next list, sidebar) to move or remove it.
- **Proof for every number.** Each amount shows the exact Hindi phrase and a timestamp into the video.
- **Honest about uncertainty.** Vague amounts ("swaad anusaar") and ingredients that are only shown, never said, are marked low confidence instead of being invented.
- **Fix the captions, fix the recipe.** Auto-captions mishear Hindi (हेल्दी → हल्दी, गुड़ → गोल्ड). Andaaz Se flags likely mistakes, you tap the right word, and the recipe rebuilds.
- **Three-tap questions for your kitchen.** "How big is your katori?", "how many spoons?", "how much is thoda sa?" One tap each, remembered for every recipe.
- **Typical amounts when the cook didn't say.** "Usually 7–15 g for gajar halwa with 500 g carrot", scaled from hand-compiled ranges in published recipes (`data/priors.json`), always shown as a range, never as a fact.
- **Step hints and checkpoints.** Each step shows ⏱ time, 🔥 heat and 👀 what to look for, a "move on when…" line, and cook mode has a built-in timer. Any step can be edited and is kept on your device.
- **Measured accuracy, inside the app.** A labelled test set with a held-out split and an ablation table (what each part of the parser adds) on the *How it works* page. Method: [docs/EVALUATION.md](docs/EVALUATION.md).

## Architecture

Green boxes run today on a laptop and in CI. Orange dashed boxes are defined in AWS CDK and SAM and checked in CI, ready for `cdk deploy`. Grey dotted boxes are optional and off by default. Read it left to right: a link or recording becomes a Hindi transcript, plain code turns the words into grams, and the result is saved. Full detail, with operations, evaluation and CI/deploy diagrams: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Image files (SVG, PNG, JPG) are in [docs/architecture/](docs/architecture/).

```mermaid
flowchart LR
  classDef today fill:#e6f4ea,stroke:#2e7d32,color:#111
  classDef ready fill:#fff4e5,stroke:#ef6c00,stroke-dasharray:6 4,color:#111
  classDef off fill:#f4f4f4,stroke:#999,stroke-dasharray:2 3,color:#555

  U["Browser<br/>web/index.html<br/>video + voice recordings in IndexedDB<br/>sound-wave player, PDF"]:::today
  LOC["Local API Gateway emulator<br/>python -m andaaz.local_lambda"]:::today
  APIGW["Amazon API Gateway<br/>HTTP API, throttled"]:::ready

  subgraph L ["AWS Lambda handler: andaaz.handlers.api (Powertools logs + EMF metrics)"]
    SRC["① Hindi transcript<br/>YouTube captions (yt-dlp) · .vtt upload<br/>· Whisper for video or voice notes<br/>(mp3, m4a, wav, WhatsApp .opus; laptop)<br/>· recipe typed in Hindi"]:::today
    P["② Parser + units table<br/>rules.py, units.json<br/>plain Python, 113 tests, no AI"]:::today
    F["③ Confidence + readable steps<br/>हिंदी + English, cook's words kept<br/>fusion.py, method.py, assist.py"]:::today
    TR["Amazon Transcribe /<br/>Translate / Bedrock"]:::off
    SRC --> P --> F
    TR -.-> SRC
    TR -.-> F
  end

  DISK[("Local folder<br/>out/api/")]:::today
  DB[("Amazon DynamoDB<br/>recipes")]:::ready
  CW["Amazon CloudWatch<br/>logs, metrics, alarms, dashboard"]:::ready
  SNS["Amazon SNS e-mail<br/>+ AWS Budgets $5"]:::ready

  U --> LOC --> SRC
  U -.->|HTTPS| APIGW -.-> SRC
  F --> DISK
  F -.-> DB
  F -.-> CW -.-> SNS
```

The web API (`andaaz/api.py`) is one module used both by the local server and by Lambda, so what you run on a laptop is what runs on AWS. Infrastructure is code (`infra/`, AWS CDK in Python).

| Step | `free` engine (default) | `bedrock` engine (optional) |
| --- | --- | --- |
| Speech | YouTube Hindi captions, or open-source Whisper (faster-whisper) | Amazon Transcribe hi-IN, or Voxtral Small on Amazon Bedrock |
| Vision | Amazon Rekognition Video (labels + on-screen text) | Amazon Nova Lite on Bedrock |
| Recipe | Rule-based Hindi amount parser | One Nova call, then the same plain-code conversion |

**Written method** (`andaaz/method.py`): the timed transcript is cut into clauses at Hindi verb endings; a clause becomes a step only if it gives an instruction (an action verb such as डालें, भून लेना है, ढक के पकाएं) and is not a tip, an option ("अगर… तो", "कर सकते हैं"), a negation or an observation ("हो गया है"). Nearby clauses join into one step. The English is built by rules from what each step contains: actions, ingredients with their measured amounts, heat ("धीमी आंच" → low heat), time ("15 मिनट") and cues like "until soft". It is plain rather than literary. With `ANDAAZ_TRANSLATE=translate` (Amazon Translate) or `=bedrock` the English comes from AWS instead, falling back to the rules if the call fails.

**Confidence:** high when speech gives an amount and the video confirms the ingredient; medium when one source gives the amount; low when the amount is vague or missing, or the sources disagree.

## Quick start (2 minutes, no AWS account needed)

```bash
git clone https://github.com/ImranFarhat01/andaaz-se && cd andaaz-se
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m andaaz.server                               # open http://localhost:8000
```

The page works like a video site: paste a Hindi recipe link in the search bar (or press **Try it on gajar ka halwa**). The watch page shows the video, ingredient cards (grams, the cook's words, confidence, ▶ timestamp), the method as clickable chapters with a हिंदी / English switch, and a full-screen **Cook mode** (one step per screen, arrow keys or swipe, keeps the screen awake). **Record** films a recipe with your camera (or takes a video file) and measures it with Whisper on your computer; on AWS this becomes Amazon Transcribe. You can scale the recipe (×½ to ×4), copy the list, download JSON or print it. If YouTube refuses the caption download, upload the `.vtt` file instead.

## Run it on AWS tooling, with no AWS account

The same Lambda function that the cloud deploy uses runs on your laptop, behind a local API Gateway (HTTP API, payload 2.0) emulator. No AWS account, no credentials, no Docker, about 1 MB to download (Powertools for AWS Lambda).

```bash
python -m andaaz.local_lambda          # open http://localhost:3000
```

Each click in the browser becomes a real API Gateway event. The handler `andaaz.handlers.api` runs with a Lambda context, and the console shows what CloudWatch Logs would show: `START` / `END` / `REPORT` lines, structured JSON logs from Powertools with the Lambda context, and CloudWatch Embedded Metric Format metrics (`RecipesCreated`, `IngredientsFound`, `AmountsGiven`, `CaptionFixes`). Limits match the cloud: 10 MB request, 6 MB response, 29 s.

AWS open-source tools used, all free and offline:

| Tool | What it does here | Needs an account? |
| --- | --- | --- |
| Powertools for AWS Lambda (Python) | structured logs, EMF metrics, Lambda context in every log line | no |
| AWS SDK for Python (boto3) | DynamoDB storage when `ANDAAZ_TABLE` is set | only to reach AWS |
| AWS CDK (`infra/`) | the whole stack as code; `cdk synth` writes the CloudFormation template (runs in CI on every push; the template is kept as a build artifact) | no |
| AWS SAM CLI (`template.yaml`) | `sam validate --lint` and `sam local generate-event` work offline; the generated event can be replayed with `python -m andaaz.local_lambda --event ev.json` | no |

Optional: `sam local start-api` runs the handler in the official Lambda container, but it needs Docker Desktop and the Lambda Python image (roughly 1 GB to download in all), so the emulator above is the light path.

## API

| Method | Path | Body / result |
| --- | --- | --- |
| `POST` | `/api/recipes` | `{"url": "<YouTube link>"}`, `{"vtt": "<caption text>", "url"?, "title"?}` or `{"text": "<recipe typed in Hindi>", "title"?}` → recipe |
| `GET` | `/api/recipes` | recent recipes |
| `GET` | `/api/recipes/<id>` | one recipe |
| `POST` | `/api/recipes/<id>/captions` | `{"edits": [{"seg": 4, "text": "…"}]}` → recipe rebuilt from corrected captions |
| `GET` | `/api/accuracy` | evaluation and ablation numbers (`data/eval_summary.json`) |
| `POST` | `/api/videos?title=…` | raw video or audio body (`video/webm`, `video/mp4`, `audio/mpeg`, `audio/ogg`, `audio/opus`, `audio/mp4`, `audio/wav`, …) → recipe via Whisper; 501 with setup help if Whisper isn't installed |
| `GET` | `/api/health` | `{"ok": true, "version": 5}` |

Errors are always `{"error": "...", "code": "...", "request_id": "..."}` with a fitting status: 400 bad input, 413 too large, 422 no Hindi captions, 502 YouTube refused, 500 never leaks internals.

## Production readiness

| Area | What is in place |
| --- | --- |
| Infrastructure as code | AWS CDK app (`infra/`), one `cdk deploy`; Lambda is built without Docker |
| Security | Least-privilege IAM (only `GetItem`/`PutItem`/`Scan` on one table, asserted in tests); S3 private, encrypted, TLS-only; input validation and size limits; no secrets in code (`aws login`); `nosniff` headers; output HTML-escaped |
| Reliability | API Gateway throttling (5 req/s, burst 10); yt-dlp timeouts and retries; caption-upload fallback when YouTube blocks cloud IPs; recipe cache by video id |
| Observability | One JSON log line per request (request id, status, latency, ingredient count); X-Ray tracing; CloudWatch alarms (errors, throttles, p95 latency, 5xx) → SNS e-mail; CloudWatch dashboard with a Logs Insights panel |
| Cost control | Serverless, pay-per-request DynamoDB, 7-day S3 expiry, 1-week log retention, optional $5 budget alert (`-c alertEmail=…`); everything is on the AWS Free plan list |
| Quality | GitHub Actions CI on every push: ruff lint, 113 unit tests on Python 3.12 and 3.14, CDK assertion tests, a smoke test of the built Lambda package, `cdk synth` |
| Accessibility | Keyboard and screen-reader friendly (labels, live regions, focus styles, skip link), light theme by default with a remembered dark-mode switch, reduced motion, mobile layout, print view |

## Failure cases we handle

Every row is checked by a test in `tests/` (the test file and name are given), so this table can't quietly go out of date: `tests/test_failure_cases.py` fails if a named test is missing.

| Situation | What Andaaz Se does | Test |
| --- | --- | --- |
| The YouTube video has no Hindi captions | Says so plainly (422) and offers two ways on: upload a .vtt file or record the video | `test_api::test_no_captions_is_422` |
| YouTube blocks the caption download | Returns 502 with "upload the .vtt instead", never a blank page | `test_api::test_youtube_block_is_502_and_crash_is_500` |
| A bad link, a wrong file type or a huge request | Rejects it with a clear message and an error code (400 / 413) | `test_api::test_rejects_bad_input` |
| A home video with no captions at all | Whisper turns the speech into text on your computer; if Whisper isn't installed, a 501 says how to set it up | `test_api::test_recorded_video_goes_through_whisper`, `test_api::test_video_upload_validation_and_no_whisper` |
| A voice note instead of a video (WhatsApp .opus, mp3, m4a, wav) | Same path as a video: Whisper, then the parser | `test_api::test_voice_only_recording_is_accepted` |
| A recipe typed instead of spoken, or typed in English/Hinglish | Hindi text goes through the same parser and step builder; other text gets a clear "write it in Hindi" (400) | `test_api::test_typed_hindi_recipe` |
| A recorded video on AWS Lambda before Transcribe is switched on | Explains why and suggests a YouTube link or a .vtt | `test_lambda_aws::test_recorded_video_on_lambda_explains_itself` |
| The AWS SDK isn't installed on this computer | The local app still runs; AWS code loads only when it is used | `test_no_boto3::test_offline_path_needs_no_boto3` |
| Amazon Transcribe is blocked on the account | Falls back to a speech model on Amazon Bedrock | `test_speech_fallback::test_fallback_to_bedrock` |
| A vague amount: "थोड़ा", "स्वाद अनुसार" | No invented grams: low confidence plus a three-tap question | `test_units::test_vague_amounts_have_no_grams`, `test_assist::test_questions_size_count_and_amount` |
| An ingredient not in the dictionary | Listed without grams instead of guessed | `test_units::test_unknown_ingredient` |
| Misheard caption words (हल्दी/हेल्दी, आता/आटा) | Flagged for a one-tap fix that rebuilds the recipe; आता after का/की is read as आटा | `test_assist::test_caption_flags_find_misheard_words`, `test_assist::test_correcting_a_caption_rebuilds_the_recipe`, `test_rules::test_flour_caption_slip_and_bare_atta_after_ragi` |
| A misheard number right before a unit ("तो कप", "आदा कप") | Read as the number it sounds like | `test_rules::test_misheard_number_words_before_a_unit` |
| "डाल दो" (put it in), not the number two | Not read as an amount | `test_rules::test_do_after_a_verb_is_not_two` |
| An option or a negation ("या बिना मलाई", "नहीं") | Not listed as an ingredient | `test_rules::test_alternatives_and_negations_are_skipped` |
| An optional extra ("आप चाहें तो काजू") | Not listed | `test_rules::test_optional_extras_are_not_listed` |
| An amount split across two caption lines | Joined back together | `test_rules::test_amount_split_across_caption_lines` |
| The same ingredient added in parts | Summed, but only when the cook says "more" | `test_rules::test_amount_added_in_parts_is_summed` |
| One amount for several items ("ये सारी चीजें 1/4 कप") | Given to each item that has no amount of its own | `test_rules::test_one_amount_for_a_group`, `test_rules::test_group_amount_does_not_steal_a_named_amount` |
| One amount sitting between two ingredient names | Goes to one of them, by whether this cook says amounts before or after names | `test_rules::test_amount_between_two_names_goes_by_the_cooks_habit` |
| Both cups and grams said ("आधा कप, वजन में 80 ग्राम") | The stated grams win | `test_rules::test_stated_weight_beats_cup_measure` |
| A unit with no number ("ग्राम") | No amount, instead of "1 g" | `test_rules::test_inch_piece_and_bare_gram` |
| The cook never says an amount | A "usually X–Y g" range, only for a matching dish and never scaled from a minor ingredient | `test_assist::test_generic_dish_word_does_not_pick_another_dish`, `test_assist::test_estimates_never_scale_from_a_minor_ingredient` |
| Nothing was said at all | An empty recipe, not a crash | `test_method::test_empty_transcript` |
| A recipe saved by an older version of the app | Rebuilt from its saved captions, with no new download | `test_lambda_aws::test_old_format_rebuilds_from_stored_transcript` |
| An unexpected server error | 500 with a request id and no stack trace | `test_api::test_youtube_block_is_502_and_crash_is_500` |

## Deploy to AWS

One command, from [AWS CloudShell](https://console.aws.amazon.com/cloudshell) (already signed in, nothing to install):

```bash
git clone https://github.com/ImranFarhat01/andaaz-se && cd andaaz-se
bash scripts/deploy.sh                     # us-east-1; prints the live URL and runs a health check
bash scripts/deploy.sh you@example.com     # optional: alarm and $5 budget e-mails
bash scripts/deploy.sh --destroy           # remove everything
```

Every resource is on the AWS Free plan list. Recipes are stored gzip-compressed in DynamoDB with their transcript, so caption fixes work on any Lambda instance.

Step by step, anywhere:

```bash
pip install -r infra/requirements.txt && npm install -g aws-cdk
python infra/build_lambda.py               # builds infra/build/api (code + yt-dlp)
cd infra && cdk synth                      # works without an AWS account
aws login && cdk bootstrap && cdk deploy   # prints Url and DashboardUrl
cdk deploy -c alertEmail=you@example.com   # optional: alarm and budget e-mails
```

## Tests

```bash
pytest -q                                  # 113 tests: units, parser, method, captions, questions, API, eval
pip install -r infra/requirements.txt && python infra/build_lambda.py
pytest -q infra/tests -c /dev/null         # CDK assertions (IAM, alarms, throttling, S3)
python -m andaaz.ablation --captions <dir> --json data/eval_summary.json   # ablation table
ruff check .
```

## Command-line pipeline (full video, Whisper, Rekognition)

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

**Readable steps that generalise.** Each step is written out plainly in Hindi and English (action, ingredients with grams, heat, time), with the cook's own words kept underneath. On 366 written Hindi recipes we never tuned on, the cooking actions in our steps match the dataset's English translation with 93% precision and 95% recall ([details](docs/EVALUATION.md#8-readable-steps-on-366-written-hindi-recipes-20-dec)).

**Generalisation, not just our videos.** On 7,244 written Hindi ingredient lines from Archana's Kitchen that we never tuned on, the parser recognises the ingredient in 98% of lines (was 84%), names the same ingredient as the English translation in 98%, and reads the same number and unit in 95% (was 30%). Half of the 1,206 recipes were used to find missing words; the other half is only scored. Details: [docs/EVALUATION.md](docs/EVALUATION.md#6-generalisation-check-on-13865-written-hindi-ingredient-lines-18-dec).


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

**Fresh held-out clip #5** (sarson ka saag + makke ki roti, 17 ingredients, two recipes in one video), scored with no tuning at all:

| Clips | Recall | Precision | Amount coverage | Median error | Within ±25% |
| --- | --- | --- | --- | --- | --- |
| Clip 5 alone | 88% | 71% | 67% | 53% | 40% |
| All held-out (clips 4 + 5) | 87% | 76% | 43% | 53% | 42% |

**Fresh held-out clip #6** (til ke laddoo, 4 ingredients), scored with no tuning. The cook says almost no amounts out loud, so it tests the "usually X–Y g" ranges:

| Clips | Recall | Precision | Amount coverage | Median error | Within ±25% |
| --- | --- | --- | --- | --- | --- |
| Clip 6 alone | 75% | 43% | 25% | 0% | 100% |
| All held-out (clips 4 + 5 + 6) | 85% | 71% | 41% | 50% | 46% |

On clip 6, ghee (एक चम्मच, 13.5 g) is exact. Cardamom powder is missed. Fennel, oil, sugar and water are extras the cook mentions in passing. The typical-amount range failed: with no til-laddoo data it matched "alsi ke laddoo", scaled from the ghee and suggested 22–38 g jaggery against about 210 g in the description. That is why ranges are only ever shown as "usually", never as the amount.

**Fresh held-out clip #9** (eggless Christmas plum cake, 23 ingredients), scored with no tuning. Caveats: YouTube marks the video "Auto-dubbed", so the Hindi may be a machine dub; nutmeg is listed twice (summed) and "cashews, almonds" share one amount (split evenly).

| Clips | Recall | Precision | Amount coverage | Median error | Within ±25% |
| --- | --- | --- | --- | --- | --- |
| Clip 9 alone | 57% | 100% | 9% | 17% | 50% |
| All held-out (clips 4 to 9) | 75% | 74% | 35% | 0% | 64% |

Everything it listed is in the recipe (no extras), and sugar (½ cup) is exact. It misses bakery ingredients the dictionary doesn't have yet (tutti frutti, cranberries, figs, apricots, blueberries, brown sugar, vanilla, orange juice). Amounts are lost where the cook gives one amount for a group ("ये सारी चीजें 1/4 कप") and where milk is added in two parts (½ + ¼ cup; we report ½).

**Three general fixes (18 Dec), then fresh held-out clip #8** (gond pak, 8 ingredients). After clips 6 and 7 we changed three things that apply to every recipe: a weight the cook says next to a cup ("आधा कप तिल, वजन में 80 ग्राम") now wins; "का आता" is read as आटा (flour); and "usually X–Y g" ranges need a distinctive dish name and a main ingredient to scale from. The tuning-set numbers did not move. Clips 6 and 7 are no longer fully held-out, so clip 8 was scored only after the fixes:

| Clips | Recall | Precision | Amount coverage | Median error | Within ±25% |
| --- | --- | --- | --- | --- | --- |
| Clip 8 alone | 75% | 67% | 50% | 0% | 100% |
| All held-out (clips 4 to 8) | 84% | 69% | 48% | 0% | 65% |

On clip 8 all four amounts it gave are exact (ghee 150 g, almonds 100 g, flour 100 g, jaggery 250 g). The description's jaggery line says "1/4 cup (250 grams)", which doesn't add up; we used 250 g. Missed: dry ginger and nutmeg, whose captions came out as "सॉल्ट" and "नट"; the caption review flags both lines.

**Fresh held-out clip #7** (ragi laddoo, 8 ingredients, grams in the description), scored with no tuning:

| Clips | Recall | Precision | Amount coverage | Median error | Within ±25% |
| --- | --- | --- | --- | --- | --- |
| Clip 7 alone | 75% | 60% | 63% | 16% | 80% |
| All held-out (clips 4 to 7) | 83% | 69% | 45% | 18% | 56% |

On clip 7, ghee, sesame, peanuts, jaggery and cardamom get amounts, 4 of 5 within ±25%. Ragi is found but its amount is lost because the captions write आटा as "आता". Nutmeg is captioned as "नेट पाउडर": the caption review flags that line, so one tap fixes it. Dry ginger is missed. The cook also says grams ("वजन में 80 ग्राम") next to cups, and the parser still uses the cup.

What went wrong on clip 5, in order of impact:
- **A spoon with no number** ("छोटी चम्मच हींग", "छोटी चम्मच अजवाइन") is read as 1 tsp, but the description says 1/4 tsp, so it is off by 300%. These should be marked *low* confidence instead of medium.
- **Two recipes in one video.** Makka flour (1/4 cup in the saag, 2 cups in the roti) and salt (1 tsp and 1/2 tsp) are each counted once, so only one portion is found.
- **A different measure than the description.** Green chillies are said as "दो छोटी चम्मच" chopped (about 5 g), while the description says 5 chillies (about 15 g).
- Missed: oil and whole dry red chillies. Extra: onion, garlic and wheat flour are mentioned in the video but not in the description.

The only code change made while scoring it was a real bug fix: decimals like "1.5 tsp" were split into "1" and "5". That change touches no Hindi parsing.

What went wrong on the held-out clip (alsi ke laddu, 13 ingredients): 6 ingredients (oats, walnuts, makhana, black pepper, cinnamon, dry ginger) are not in the ingredient dictionary yet, and the cook mostly names ingredients without saying amounts (they are only in the description). The next fix is a much larger Indian pantry dictionary; held-out numbers will be re-measured on new clips after that.

Known misses on clip 2: auto-captions turn "हेल्दी" into "हल्दी" and "गुड़" into "गोल्ड", so "हाफ केजी गुड़" is lost; the speaker says "वन टेबल स्पून हल्दी" while the description says 1 tsp (counted as a 200% error).

The 4 missing amounts in clip 1 (khoya, cashews, almonds, raisins) are never spoken in this video, only shown. They come out as low confidence, which is correct; filling them is the job of the vision step.

## Built with AI coding tools

- **Claude Code** (Anthropic): helped plan the architecture, wrote the first version of the pipeline, unit conversion code, tests and eval script. All code was reviewed and run by me.

## Videos used

These public YouTube videos are the samples on the home page and the evaluation set. They belong to their creators. Andaaz Se never downloads, stores or re-hosts a video: it plays through YouTube's official embedded player (views count for the creator), shows the channel name and a link on every recipe, and reads only the video's own captions as a transcript. The caption files are not in this repository. Each label file in `data/labels/` holds only the ingredient amounts the creator published in the description, as ground truth for scoring.

| Video | Creator (YouTube channel) | Used for |
| --- | --- | --- |
| [Gajar ka halwa](https://youtu.be/Itmgm80jDJA) | Kabita's Kitchen | sample, tuning |
| [Thekua](https://youtu.be/_rB-5afoj38) | Kabita's Kitchen | sample, tuning |
| [Alsi gond laddoo](https://youtu.be/oaG80upQX5U) | Cooking Arts By Pooja | tuning |
| [Alsi ke laddu](https://youtu.be/bv8GhJsomIQ) | bharatzkitchen HINDI | test |
| [Sarson ka saag & makke ki roti](https://youtu.be/scqJKXyc_kI) | NishaMadhulika | sample, test |
| [Til ke laddoo](https://youtu.be/b5bd57OPBZA) | Kunal Kapur | test |
| [Ragi laddoo](https://youtu.be/TqftpXbHhdo) | NishaMadhulika | test |
| [Gond pak](https://youtu.be/qdUZUE_cqEw) | NishaMadhulika | test, shown in screenshots |
| [Eggless Christmas plum cake](https://youtu.be/n3KHtEVimes) | Traditional Kitchen Recipes | test |
| [Idiyappam](https://youtu.be/2oAwtUHsu0Y) | Masala Kitchen | tried on my laptop; shown in screenshots ([EVALUATION.md](docs/EVALUATION.md)) |
| [Green Papaya Fry / Raw Papaya Curry](https://youtu.be/HLnFJY2CWZ8) | NishaMadhulika | tried on my laptop; shown in screenshots |
| [Dabeli (Kutchi dabeli)](https://youtu.be/6WVwcE76oRo) | NishaMadhulika | tried on my laptop; shown in screenshots |

The app shows each video's channel name on its card and on the watch page, and plays it through YouTube's own player.

If you made one of these videos and would like it removed, open an issue and it will be taken out.

## Credits

- Unit sizes and densities: see `data/units.json` (`_sources`) and `data/lexicon.json` (a source per ingredient). Cup and piece weights from the Indian Nutrient Databank (Jaacks et al., `Units.xlsx`, citing USDA FoodData Central and the *Art & Science of Cooking* and *Basic Food Preparation* manuals) and USDA FoodData Central.
- Generalisation test data: "6000+ Indian Food Recipes Dataset" (Archana's Kitchen), Mendeley Data, CC BY 4.0. Used only for scoring; not stored in this repository.
- Ideas, not code, from other public Andaaz Se projects: per-cup weights with a cited source, and reference ranges from published recipes.
- YouTube captions are fetched with yt-dlp (Unlicense) and used only as a transcript.
- Third-party libraries: boto3 (Apache 2.0), faster-whisper (MIT) running OpenAI Whisper weights (MIT), pytest (MIT), FFmpeg (LGPL/GPL, used as an external tool).

## License

MIT
