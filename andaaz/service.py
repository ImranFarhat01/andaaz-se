"""One function per API route, shared by the local server and the AWS Lambda handlers.

Storage is a folder locally (out/api/) and S3 + DynamoDB on AWS (see andaaz/handlers.py).
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .captions import parse_captions
from .fusion import finalize
from .rules import extract
from .youtube import fetch_captions, video_id

STORE = Path(os.environ.get("ANDAAZ_STORE", "out/api"))


def build_recipe(vtt: Path, meta: dict) -> dict:
    t0 = time.time()
    transcript = parse_captions(vtt)
    recipe = finalize(extract(transcript), None)
    recipe["title"] = meta.get("title") or recipe.get("title")
    recipe["video"] = {k: meta.get(k) for k in ("id", "title", "channel", "duration")}
    recipe["meta"] = {"engine": "free", "speech": "youtube-captions", "extract": "rules",
                      "seconds": round(time.time() - t0, 2), "caption_lines": len(transcript["segments"])}
    recipe["id"] = meta["id"]
    return recipe


def recipe_from_youtube(url: str) -> dict:
    vid = video_id(url)
    cached = get_recipe(vid)
    if cached:
        return cached
    vtt, meta = fetch_captions(url, STORE / "captions")
    recipe = build_recipe(vtt, meta)
    STORE.mkdir(parents=True, exist_ok=True)
    (STORE / f"{vid}.json").write_text(json.dumps(recipe, ensure_ascii=False, indent=2), encoding="utf-8")
    return recipe


def get_recipe(rid: str) -> dict | None:
    f = STORE / f"{rid}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() and rid.replace("-", "").replace("_", "").isalnum() else None


def list_recipes() -> list[dict]:
    out = []
    for f in sorted(STORE.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        r = json.loads(f.read_text(encoding="utf-8"))
        out.append({"id": r["id"], "title": r.get("title"), "channel": (r.get("video") or {}).get("channel"),
                    "ingredients": len(r["ingredients"])})
    return out
