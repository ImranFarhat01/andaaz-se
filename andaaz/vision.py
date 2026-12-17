"""Nova 2 Lite watches the video (frames only, no audio) and lists what was added to the pan."""
from __future__ import annotations

from pathlib import Path

from . import aws
from .llm import converse_json

INLINE_LIMIT = 24 * 1024 * 1024   # Bedrock inline payload limit is 25 MB

SYSTEM = """You watch Indian home-cooking videos and log every moment an ingredient is added.
You only see frames, not audio. Be literal: report what is visible, never guess amounts you cannot see.
Return ONLY a JSON array. Each item:
{"t": seconds from start (number),
 "ingredient": short name as an Indian cook would say it, Hinglish ok (e.g. "atta", "ghee", "haldi"),
 "action": "added" | "poured" | "sprinkled" | "stirred_in" | "shown",
 "vessel": the measuring thing used: "katori" | "mutthi" (hand) | "chutki" (pinch) | "chammach" | "tsp" | "tbsp" | "cup" | "glass" | "ladle" | "packet" | "none" | "unknown",
 "fullness": how full the vessel was: "heaped" | "full" | "half" | "quarter" | "unknown",
 "count": number of vessel-fulls or pieces if clearly visible, else null,
 "on_screen_text": any amount written on screen, else null}
If no ingredients are added, return []."""


def video_block(video: Path, s3_uri: str | None) -> dict:
    if video.stat().st_size <= INLINE_LIMIT or not s3_uri:
        return {"video": {"format": "mp4", "source": {"bytes": video.read_bytes()}}}
    return {"video": {"format": "mp4", "source": {"s3Location": {"uri": s3_uri, "bucketOwner": aws.account_id()}}}}


def video_events(video: Path, s3_uri: str | None = None) -> list[dict]:
    content = [video_block(video, s3_uri),
               {"text": "List every ingredient addition in this cooking video as the JSON array described."}]
    events = converse_json(SYSTEM, content, max_tokens=6000)
    if isinstance(events, dict):
        events = events.get("events", [])
    out = []
    for e in events:
        try:
            out.append({**e, "t": round(float(e.get("t", 0)), 1)})
        except (TypeError, ValueError):
            continue
    return sorted(out, key=lambda e: e["t"])
