"""One command: video -> recipe JSON with grams.

    python -m andaaz.pipeline my_clip.mp4                 # free engine: Whisper + Rekognition + rules
    python -m andaaz.pipeline --captions clip.hi.vtt --no-aws   # YouTube captions + rules: fastest, no downloads
    python -m andaaz.pipeline my_clip.mp4 --no-aws        # Whisper + rules only, runs fully offline
    python -m andaaz.pipeline my_clip.mp4 --engine bedrock  # Transcribe/Voxtral + Nova (when Bedrock works)
    python -m andaaz.pipeline my_clip.mp4 --mode speech   # ablation: speech only
    python -m andaaz.pipeline my_clip.mp4 --reuse         # re-run the cheap part on saved outputs

Engines
  free     speech: open-source Whisper (local or Lambda)  vision: Amazon Rekognition Video
           recipe: rule-based Hindi amount parser. No Bedrock needed (AWS Free plan friendly).
  bedrock  speech: Amazon Transcribe, else Voxtral on Bedrock  vision + recipe: Amazon Nova.

Writes out/<clip>/<engine>/{transcript,video_events,fusion_raw_<mode>,recipe[_mode]}.json.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from . import aws, llm, media, rules
from .fusion import finalize
from .method import build_method

# Rough per-video cost line (USD). Check the pricing pages.
PRICE_TRANSCRIBE_PER_MIN = 0.024


def _save(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def clip_name(video: Path | None, captions: Path | None) -> str:
    if video:
        return video.stem
    return captions.name.split(".")[0]   # clip.hi.vtt -> clip


def run(video: Path | None, mode: str = "fused", reuse: bool = False, vocab: bool = True, out_root: Path = Path("out"),
        engine: str = "free", use_aws: bool = True, captions: Path | None = None) -> dict:
    t0 = time.time()
    clip = clip_name(video, captions)
    if video is None and (use_aws or not captions):
        raise SystemExit("a video file is needed unless you use --captions with --no-aws")
    out = out_root / clip / engine
    if not use_aws and engine != "free":
        raise SystemExit("--no-aws only works with --engine free")
    if not use_aws and mode == "video":
        raise SystemExit("--mode video needs AWS (Rekognition)")
    if not use_aws:
        mode = "speech" if mode == "fused" else mode
    transcript = _load(out / "transcript.json") if reuse else None
    if captions and transcript is None and mode in ("fused", "speech"):
        from .captions import parse_captions
        print(f"> using captions {captions.name} as the transcript")
        transcript = parse_captions(captions)
        _save(out / "transcript.json", transcript)
        print(f"  {len(transcript['segments'])} caption lines")
    events = _load(out / "video_events.json") if reuse else None
    minutes = media.duration_sec(video) / 60 if video else 0.0

    need_speech = mode in ("fused", "speech") and transcript is None
    need_video = mode in ("fused", "video") and events is None
    if use_aws and (need_video or (need_speech and engine == "bedrock")):
        print(f"> account {aws.account_id()}, region {aws.REGION}, bucket {aws.ensure_bucket()}")
    if need_speech:
        print("> extracting audio (ffmpeg)")
        audio = media.extract_audio(video, out / "audio.flac")
        if engine == "free":
            from .whisper_speech import transcribe_whisper
            print("> Hindi speech to text (open-source Whisper)")
            transcript = transcribe_whisper(audio)
        else:
            from . import speech
            print(f"> Hindi speech to text (backend: {aws.SPEECH_BACKEND})")
            transcript = speech.transcribe_auto(audio, lambda: aws.upload(audio, f"uploads/{clip}/audio.flac"), use_vocab=vocab)
        _save(out / "transcript.json", transcript)
        print(f"  {len(transcript['segments'])} segments, {len(transcript['words'])} words")
    if need_video:
        print("> normalizing video to 480p (ffmpeg)")
        small = media.normalize_video(video, out / "video_480p.mp4")
        if engine == "free":
            from . import rekognition_vision
            uri = aws.upload(small, f"uploads/{clip}/video_480p.mp4")
            print("> Amazon Rekognition Video: labels + on-screen text (takes a minute or two)")
            events = rekognition_vision.video_events(uri)
        else:
            from . import vision
            uri = aws.upload(small, f"uploads/{clip}/video_480p.mp4") if small.stat().st_size > vision.INLINE_LIMIT else None
            print(f"> Nova reading video frames ({aws.MODEL_ID})")
            events = vision.video_events(small, uri)
        _save(out / "video_events.json", events)
        print(f"  {len(events)} visual events")

    use_t = transcript if mode in ("fused", "speech") else None
    use_e = events if mode in ("fused", "video") else None
    raw_path = out / f"fusion_raw_{mode}.json"
    raw = _load(raw_path) if reuse else None
    if raw is None:
        if engine == "free":
            print("> extracting ingredients and amounts (rules, no LLM)")
            raw = rules.extract(use_t, use_e)
        else:
            from .fusion import fuse_raw
            print(f"> fusing speech + video ({aws.MODEL_ID})")
            raw = fuse_raw(use_t, use_e)
        _save(raw_path, raw)
    recipe = finalize(raw, use_e)
    if transcript and mode != "video":
        recipe["method"] = build_method(transcript, recipe)
        recipe["steps"] = recipe.get("steps") or [m["en"] for m in recipe["method"]]

    used_transcribe = need_speech and transcript.get("backend") == "transcribe"
    cost = (minutes * PRICE_TRANSCRIBE_PER_MIN if used_transcribe else 0) + llm.COST["usd"]
    recipe["meta"] = {"clip": clip, "mode": mode, "engine": engine, "seconds": round(time.time() - t0, 1),
                      "video_minutes": round(minutes, 2), "model": aws.MODEL_ID if engine == "bedrock" else None,
                      "region": aws.REGION if use_aws else None,
                      "speech_backend": (transcript or {}).get("backend"),
                      "tokens": dict(llm.USAGE), "est_cost_usd": round(cost, 4)}
    name = "recipe.json" if mode == "fused" else f"recipe_{mode}.json"
    _save(out / name, recipe)
    if not use_aws:
        return recipe
    try:
        aws.client("s3").put_object(Bucket=aws.bucket_name(), Key=f"recipes/{clip}/{name}",
                                    Body=json.dumps(recipe, ensure_ascii=False).encode(), ContentType="application/json")
    except Exception as e:  # saving to S3 is a nice-to-have on Day 1
        print(f"  ! could not copy recipe to S3: {e}")
    return recipe


def print_recipe(r: dict) -> None:
    print(f"\n== {r.get('title') or 'Recipe'} ==")
    for i in r["ingredients"]:
        amt = f"{i['amount']:g} {i['amount_unit']}" if i["amount"] is not None else "to taste"
        t = f"{int(i['t'] // 60)}:{int(i['t'] % 60):02d}" if isinstance(i.get("t"), (int, float)) else "--"
        print(f"  {i['name']:<22} {amt:>10}   \"{i['phrase']}\"  @{t}  [{i['confidence']}]")
    for n, s in enumerate(r.get("steps", []), 1):
        print(f"  {n}. {s}")
    m = r["meta"]
    print(f"\n{m['seconds']}s, ~${m['est_cost_usd']} ({m['tokens']['inputTokens']} in / {m['tokens']['outputTokens']} out tokens)")


def main() -> None:
    ap = argparse.ArgumentParser(description="Andaaz Se: Hindi cooking video -> measured recipe")
    ap.add_argument("video", type=Path, nargs="?")
    ap.add_argument("--captions", type=Path, help=".vtt/.srt subtitles to use instead of speech-to-text")
    ap.add_argument("--engine", choices=["free", "bedrock"], default="free")
    ap.add_argument("--no-aws", action="store_true", help="free engine only: Whisper + rules on your laptop, no AWS calls")
    ap.add_argument("--mode", choices=["fused", "speech", "video"], default="fused")
    ap.add_argument("--reuse", action="store_true", help="reuse saved transcript/video events/fusion output in out/")
    ap.add_argument("--no-vocab", action="store_true", help="skip the Transcribe custom vocabulary")
    ap.add_argument("--out", type=Path, default=Path("out"))
    a = ap.parse_args()
    for f in (a.video, a.captions):
        if f and not f.exists():
            raise SystemExit(f"no such file: {f}")
    r = run(a.video, a.mode, a.reuse, not a.no_vocab, a.out, a.engine, not a.no_aws, a.captions)
    print_recipe(r)
    print(f"\nsaved {a.out / clip_name(a.video, a.captions) / a.engine}")


if __name__ == "__main__":
    main()
