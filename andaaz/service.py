"""One function per API route, shared by the local server and the AWS Lambda handler.

Storage: a folder locally (out/api/), a DynamoDB table on AWS (env ANDAAZ_TABLE).
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path

from . import assist
from .captions import parse_captions
from .fusion import finalize
from .method import build_method
from .rules import extract
from .youtube import fetch_captions, video_id

STORE = Path(os.environ.get("ANDAAZ_STORE", "out/api"))
TABLE = os.environ.get("ANDAAZ_TABLE")   # set in Lambda by the CDK stack
# bump when the recipe format changes, so saved recipes are rebuilt instead of served stale
VERSION = 13   # bump when parser output changes so saved recipes rebuild
# history: 2 method, 3 polish, 4 rounding, 5 transcript/flags/questions/estimates/hints,
# 6 filler words, inch pieces, dhaniya powder, 7 shared amounts, "डाल दो", 8 ata/maida,
# 9 "तो कप", 10 no YouTube call-to-action steps, 11 readable Hindi steps, 12 merged repeats


def _table():
    import boto3
    return boto3.resource("dynamodb").Table(TABLE)


def _save(recipe: dict) -> None:
    body = json.dumps(recipe, ensure_ascii=False)
    if TABLE:
        # gzip keeps long videos (transcript included) far below DynamoDB's 400 KB item limit
        _table().put_item(Item={"id": recipe["id"], "created": int(time.time()), "title": recipe.get("title") or "",
                                "channel": (recipe.get("video") or {}).get("channel") or "",
                                "n": len(recipe["ingredients"]), "steps": len(recipe.get("method") or []),
                                "bodyz": gzip.compress(body.encode("utf-8"))})
        return
    STORE.mkdir(parents=True, exist_ok=True)
    (STORE / f"{recipe['id']}.json").write_text(body, encoding="utf-8")


def build_recipe(vtt: Path, meta: dict) -> dict:
    return recipe_from_transcript(parse_captions(vtt), meta)


def recipe_from_transcript(transcript: dict, meta: dict, speech: str = "youtube-captions") -> dict:
    t0 = time.time()
    recipe = finalize(extract(transcript), None)
    recipe["title"] = meta.get("title") or recipe.get("title")      # the method names the dish ("ठेकुआ को तलें")
    recipe["method"] = build_method(transcript, recipe)
    recipe["steps"] = [m["en"] for m in recipe["method"]]
    recipe["title"] = meta.get("title") or recipe.get("title")
    recipe["video"] = {k: meta.get(k) for k in ("id", "title", "channel", "duration")}
    recipe["meta"] = {"engine": "free", "speech": speech, "extract": "rules",
                      "seconds": round(time.time() - t0, 2), "caption_lines": len(transcript["segments"]),
                      "version": VERSION}
    recipe["id"] = meta["id"]
    recipe["transcript"] = {"segments": [{"t": sg["t"], "end": sg.get("end", sg["t"]), "text": sg["text"]}
                                         for sg in transcript.get("segments", [])]}
    recipe["caption_flags"] = assist.caption_flags(transcript)
    assist.add_questions(recipe)
    assist.add_estimates(recipe)
    return recipe


def correct_captions(rid: str, edits: list) -> dict:
    """Apply the user's caption fixes and re-read the recipe from the corrected text."""
    r = get_recipe(rid)
    if not r or not r.get("transcript"):
        raise FileNotFoundError("No captions saved for this recipe. Measure it again first.")
    transcript, n = assist.apply_edits(r["transcript"], edits)
    if not n:
        return r
    fixed = recipe_from_transcript(transcript, {**(r.get("video") or {}), "id": rid, "title": r.get("title")},
                                   speech=(r.get("meta") or {}).get("speech", "youtube-captions"))
    fixed["meta"]["corrected_lines"] = n + (r.get("meta") or {}).get("corrected_lines", 0)
    _save(fixed)
    return fixed


def recipe_from_youtube(url: str) -> dict:
    vid = video_id(url)
    cached = get_recipe(vid)
    if cached and (cached.get("meta") or {}).get("version") == VERSION:
        return cached
    saved = STORE / "captions" / f"{vid}.hi.vtt"
    if cached and saved.exists():          # older format: rebuild from the saved captions, no download
        vtt, meta = saved, {**(cached.get("video") or {}), "id": vid}
    else:
        vtt, meta = fetch_captions(url, STORE / "captions")
    recipe = build_recipe(vtt, meta)
    _save(recipe)
    return recipe


def recipe_from_vtt(vtt_text: str, url: str = "", title: str = "") -> dict:
    """Fallback when YouTube blocks caption downloads (common from cloud IPs): send the .vtt text itself."""
    vid = video_id(url) if url else "upload-" + hashlib.sha256(vtt_text.encode("utf-8")).hexdigest()[:12]
    STORE.mkdir(parents=True, exist_ok=True)
    f = STORE / f"{vid}.hi.vtt"
    f.write_text(vtt_text, encoding="utf-8")
    recipe = build_recipe(f, {"id": vid, "title": title or None})
    _save(recipe)
    return recipe


class SpeechUnavailable(RuntimeError):
    """Raised when a recorded video can't be transcribed on this machine (no Whisper or no ffmpeg)."""


def recipe_from_video(data: bytes, suffix: str = ".webm", title: str = "") -> dict:
    """A video recorded or uploaded in the browser: ffmpeg -> Whisper (local) -> same parser.
    On AWS this path becomes S3 upload -> Amazon Transcribe hi-IN, once the account allows it."""
    from . import media
    digest = hashlib.sha256(data).hexdigest()[:12]
    rid = "rec-" + digest
    cached = get_recipe(rid)
    if cached and (cached.get("meta") or {}).get("version") == VERSION:
        return cached
    folder = STORE / "recordings"
    folder.mkdir(parents=True, exist_ok=True)
    video = folder / f"{rid}{suffix}"
    video.write_bytes(data)
    try:
        from .whisper_speech import transcribe_whisper
        try:
            audio = media.extract_audio(video, folder / f"{rid}.flac")
        except (SystemExit, FileNotFoundError):
            # No ffmpeg on this computer: faster-whisper decodes the video itself (PyAV),
            # so a home video still works without a separate ffmpeg install.
            audio = video
        transcript = transcribe_whisper(audio)
    except (ImportError, SystemExit, FileNotFoundError) as e:
        if os.environ.get("LAMBDA_TASK_ROOT"):   # set only inside real AWS Lambda
            raise SpeechUnavailable(
                "Recorded videos need Amazon Transcribe, which isn't switched on for this deployment yet. "
                "Paste a YouTube link, or upload the video's .vtt captions instead.") from e
        raise SpeechUnavailable(
            "Recording saved, but speech-to-text isn't set up on this computer. Install it once with "
            "`pip install -r requirements-whisper.txt`, or deploy to AWS to use Amazon Transcribe.") from e
    except subprocess.CalledProcessError as e:
        raise ValueError("Couldn't read that video file. Try recording again or upload an mp4.") from e
    recipe = recipe_from_transcript(transcript, {"id": rid, "title": title or "My recorded recipe"}, speech="whisper")
    _save(recipe)
    return recipe


def text_transcript(text: str) -> dict:
    """A typed Hindi recipe read like speech: each sentence (।, ?, !, or a new line) becomes one 'line'.
    Lines get 5-second steps, so the step builder groups them as it would a slow, clear cook."""
    lines = [x.strip(" ,") for x in re.split(r"[।॥?!\n]+|\.(?!\d)", text) if x.strip(" ,")]
    return {"text": " ".join(lines), "language": "hi", "backend": "typed",
            "segments": [{"t": 7.0 * i, "end": 7.0 * i + 5, "text": ln + "।"} for i, ln in enumerate(lines)]}


def recipe_from_text(text: str, title: str = "") -> dict:
    """A recipe typed or pasted in Hindi: the same parser and step builder, no speech-to-text."""
    rid = "txt-" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    recipe = recipe_from_transcript(text_transcript(text), {"id": rid, "title": title or "My written recipe"}, speech="typed")
    _save(recipe)
    return recipe


def create(body: dict) -> dict:
    """body is already validated by andaaz.api.validate."""
    if body.get("text"):
        return recipe_from_text(body["text"], body.get("title", ""))
    if body.get("vtt"):
        return recipe_from_vtt(body["vtt"], body.get("url", ""), body.get("title", ""))
    return recipe_from_youtube(body.get("url", ""))


def _valid_id(rid: str) -> bool:
    return 0 < len(rid) <= 40 and rid.replace("-", "").replace("_", "").isalnum()


def get_recipe(rid: str) -> dict | None:
    if not _valid_id(rid):
        return None
    if TABLE:
        item = _table().get_item(Key={"id": rid}).get("Item")
        if not item:
            return None
        if "bodyz" in item:
            return json.loads(gzip.decompress(bytes(item["bodyz"])).decode("utf-8"))
        return json.loads(item["body"])
    f = STORE / f"{rid}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def get_current(rid: str) -> dict | None:
    """get_recipe, but a recipe saved in an older format is rebuilt from its saved captions first."""
    r = get_recipe(rid)
    if not r or (r.get("meta") or {}).get("version") == VERSION:
        return r
    if r.get("transcript"):                # saved transcript (also on AWS, where /tmp is wiped)
        fresh = recipe_from_transcript(r["transcript"], {**(r.get("video") or {}), "id": rid, "title": r.get("title")},
                                       speech=(r.get("meta") or {}).get("speech", "youtube-captions"))
        _save(fresh)
        return fresh
    if (STORE / "captions" / f"{rid}.hi.vtt").exists():
        return recipe_from_youtube(f"https://youtu.be/{rid}")
    return r


def list_recipes() -> list[dict]:
    if TABLE:
        items = _table().scan(ProjectionExpression="id, title, channel, n, steps, created", Limit=200).get("Items", [])
        items.sort(key=lambda i: int(i.get("created", 0)), reverse=True)
        return [{"id": i["id"], "title": i.get("title"), "channel": i.get("channel"), "ingredients": int(i.get("n", 0)),
                 "steps": int(i.get("steps", 0))} for i in items[:50]]
    out = []
    for f in sorted(STORE.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        r = json.loads(f.read_text(encoding="utf-8"))
        out.append({"id": r["id"], "title": r.get("title"), "channel": (r.get("video") or {}).get("channel"),
                    "ingredients": len(r["ingredients"]), "steps": len(r.get("method") or [])})
    return out
