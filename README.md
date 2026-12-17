# Andaaz Se

**Your nani's recipe video, finally with measurements.**

Andaaz Se turns a Hindi home-cooking video into a measured recipe. Every "ek katori", "ek mutthi" and "chutki bhar" becomes grams or ml, with a confidence score and the video timestamp where it happened.

Built for the WeMakeDevs x AWS Winter Hacks hackathon (Dec 17 to 20, 2026).

> Status: Day 1 MVP. A command-line pipeline that runs on AWS. The web app, Step Functions pipeline and Strands agent come on Day 2.

## How it works (Day 1)

```
video.mp4
  ├─ ffmpeg → 16 kHz FLAC → S3 → Amazon Transcribe (hi-IN, kitchen vocabulary) → Hindi words with timestamps
  ├─ ffmpeg → 480p → Amazon Bedrock Nova 2 Lite (video frames) → "what was added, in what vessel, when"
  └─ Nova 2 Lite fusion call → ingredient list with the spoken phrase ("दो कटोरी")
        → convert_measure (plain Python + units table) → grams / ml
        → confidence rules (plain Python) → recipe.json (local + S3)
```

The model never does arithmetic. It only reports what was said and seen. Grams come from `andaaz/units.py`, which is unit-tested, and from `data/units.json`, which you calibrate by weighing your own katori, mutthi and chutki.

**Confidence:** high when speech gives a unit and the video agrees; medium when only one source gives the amount; low when the amount is vague ("swaad anusaar") or the sources disagree.

## AWS services used

| Service | What for |
| --- | --- |
| Amazon Transcribe (hi-IN, custom vocabulary) | Hindi speech to text with word timestamps |
| Amazon Bedrock, Nova 2 Lite | Reads video frames; merges speech and video into an ingredient list |
| Amazon S3 | Uploads (auto-deleted after 7 days), transcripts, recipes |

## Run it

Needs Python 3.12+, ffmpeg, and AWS credentials for us-east-1 (`aws login`).

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pytest -q                          # unit conversion tests, no AWS needed

python -m andaaz.pipeline path/to/gajar_halwa.mp4
```

Outputs land in `out/<clip>/`: `transcript.json`, `video_events.json`, `recipe.json`. Re-run the cheap plain-code part without calling AWS again with `--reuse`.

Ablation (speech only, video only):

```bash
python -m andaaz.pipeline clip.mp4 --mode speech --reuse
python -m andaaz.pipeline clip.mp4 --mode video --reuse
```

## Evaluation

Put one label file per clip in `data/labels/<clip>.json` (see `data/labels/_example.json`), then:

```bash
python -m andaaz.eval                 # fused
python -m andaaz.eval --mode speech   # ablation
```

Metrics: ingredient recall and precision, median absolute % error on amounts, share within ±25%, timestamp hit rate (±10 s), and error by confidence level.

| Version | Clips | Recall | Precision | Median error | Within ±25% | Timestamp hits |
| --- | --- | --- | --- | --- | --- | --- |
| Day 1 baseline | – | – | – | – | – | – |

## Built with AI coding tools

- **Claude Code** (Anthropic): helped plan the architecture, wrote the first version of the pipeline, unit conversion code, tests and eval script. All code was reviewed and run by me.

## Credits

- Ingredient densities are approximate kitchen values; units are calibrated at home.
- Third-party libraries: boto3 (Apache 2.0), pytest (MIT), FFmpeg (LGPL/GPL, used as an external tool).

## License

MIT
