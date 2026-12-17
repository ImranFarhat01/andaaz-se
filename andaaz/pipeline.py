"""One command: video -> recipe JSON with grams.

    python -m andaaz.pipeline my_clip.mp4                 # fused (speech + video)
    python -m andaaz.pipeline my_clip.mp4 --mode speech   # ablation: speech only
    python -m andaaz.pipeline my_clip.mp4 --reuse         # re-run fusion on saved AWS outputs

Writes out/<clip>/{transcript,video_events,fusion_raw,recipe[_mode]}.json and copies recipe to S3.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from . import aws, llm, media, speech, vision
from .fusion import finalize, fuse_raw

# On-demand prices used only for a rough per-video cost line (USD). Check the pricing pages.
PRICE_TRANSCRIBE_PER_MIN = 0.024
PRICE_NOVA2_LITE_IN_PER_1K = 0.00033
PRICE_NOVA2_LITE_OUT_PER_1K = 0.00275


def _save(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def run(video: Path, mode: str = "fused", reuse: bool = False, vocab: bool = True, out_root: Path = Path("out")) -> dict:
    t0 = time.time()
    clip = video.stem
    out = out_root / clip
    transcript = _load(out / "transcript.json") if reuse else None
    events = _load(out / "video_events.json") if reuse else None
    minutes = media.duration_sec(video) / 60

    need_speech = mode in ("fused", "speech") and transcript is None
    need_video = mode in ("fused", "video") and events is None
    if need_speech or need_video:
        print(f"> account {aws.account_id()}, region {aws.REGION}, bucket {aws.ensure_bucket()}")
    if need_speech:
        print("> extracting audio (ffmpeg)")
        audio = media.extract_audio(video, out / "audio.flac")
        uri = aws.upload(audio, f"uploads/{clip}/audio.flac")
        print(f"> Transcribe hi-IN on {uri} (takes ~1/3 of clip length)")
        transcript = speech.transcribe(uri, use_vocab=vocab)
        _save(out / "transcript.json", transcript)
        print(f"  {len(transcript['segments'])} segments, {len(transcript['words'])} words")
    if need_video:
        print("> normalizing video to 480p (ffmpeg)")
        small = media.normalize_video(video, out / "video_480p.mp4")
        uri = aws.upload(small, f"uploads/{clip}/video_480p.mp4") if small.stat().st_size > vision.INLINE_LIMIT else None
        print(f"> Nova 2 Lite reading frames ({aws.MODEL_ID})")
        events = vision.video_events(small, uri)
        _save(out / "video_events.json", events)
        print(f"  {len(events)} visual events")

    use_t = transcript if mode in ("fused", "speech") else None
    use_e = events if mode in ("fused", "video") else None
    raw_path = out / f"fusion_raw_{mode}.json"
    raw = _load(raw_path) if reuse else None
    if raw is None:
        print("> fusing speech + video (Nova 2 Lite)")
        raw = fuse_raw(use_t, use_e)
        _save(raw_path, raw)
    recipe = finalize(raw, use_e)

    cost = (minutes * PRICE_TRANSCRIBE_PER_MIN if need_speech else 0) \
        + llm.USAGE["inputTokens"] / 1000 * PRICE_NOVA2_LITE_IN_PER_1K \
        + llm.USAGE["outputTokens"] / 1000 * PRICE_NOVA2_LITE_OUT_PER_1K
    recipe["meta"] = {"clip": clip, "mode": mode, "seconds": round(time.time() - t0, 1),
                      "video_minutes": round(minutes, 2), "model": aws.MODEL_ID,
                      "tokens": dict(llm.USAGE), "est_cost_usd": round(cost, 4)}
    name = "recipe.json" if mode == "fused" else f"recipe_{mode}.json"
    _save(out / name, recipe)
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
    ap.add_argument("video", type=Path)
    ap.add_argument("--mode", choices=["fused", "speech", "video"], default="fused")
    ap.add_argument("--reuse", action="store_true", help="reuse saved transcript/video events/fusion output in out/")
    ap.add_argument("--no-vocab", action="store_true", help="skip the Transcribe custom vocabulary")
    ap.add_argument("--out", type=Path, default=Path("out"))
    a = ap.parse_args()
    if not a.video.exists():
        raise SystemExit(f"no such file: {a.video}")
    r = run(a.video, a.mode, a.reuse, not a.no_vocab, a.out)
    print_recipe(r)
    print(f"\nsaved {a.out / a.video.stem}")


if __name__ == "__main__":
    main()
