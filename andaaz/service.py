"""One function per API route, shared by the local server and the AWS Lambda handler.

Storage: a folder locally (out/api/), a DynamoDB table on AWS (env ANDAAZ_TABLE).
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from .captions import parse_captions
from .fusion import finalize
from .method import build_method
from .rules import extract
from .youtube import fetch_captions, video_id

STORE = Path(os.environ.get("ANDAAZ_STORE", "out/api"))
TABLE = os.environ.get("ANDAAZ_TABLE")   # set in Lambda by the CDK stack
# bump when the recipe format changes, so saved recipes are rebuilt instead of served stale
VERSION = 4   # 2: written method, 3: method polish, 4: same rounding as the table, "X or Y"


def _table():
    import boto3
    return boto3.resource("dynamodb").Table(TABLE)


def _save(recipe: dict) -> None:
    body = json.dumps(recipe, ensure_ascii=False)
    if TABLE:
        _table().put_item(Item={"id": recipe["id"], "created": int(time.time()), "title": recipe.get("title") or "",
                                "channel": (recipe.get("video") or {}).get("channel") or "",
                                "n": len(recipe["ingredients"]), "body": body})
        return
    STORE.mkdir(parents=True, exist_ok=True)
    (STORE / f"{recipe['id']}.json").write_text(body, encoding="utf-8")


def build_recipe(vtt: Path, meta: dict) -> dict:
    t0 = time.time()
    transcript = parse_captions(vtt)
    recipe = finalize(extract(transcript), None)
    recipe["method"] = build_method(transcript, recipe)
    recipe["steps"] = [m["en"] for m in recipe["method"]]
    recipe["title"] = meta.get("title") or recipe.get("title")
    recipe["video"] = {k: meta.get(k) for k in ("id", "title", "channel", "duration")}
    recipe["meta"] = {"engine": "free", "speech": "youtube-captions", "extract": "rules",
                      "seconds": round(time.time() - t0, 2), "caption_lines": len(transcript["segments"]),
                      "version": VERSION}
    recipe["id"] = meta["id"]
    return recipe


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


def create(body: dict) -> dict:
    """body is already validated by andaaz.api.validate."""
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
        return json.loads(item["body"]) if item else None
    f = STORE / f"{rid}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def get_current(rid: str) -> dict | None:
    """get_recipe, but a recipe saved in an older format is rebuilt from its saved captions first."""
    r = get_recipe(rid)
    if r and (r.get("meta") or {}).get("version") != VERSION and (STORE / "captions" / f"{rid}.hi.vtt").exists():
        return recipe_from_youtube(f"https://youtu.be/{rid}")
    return r


def list_recipes() -> list[dict]:
    if TABLE:
        items = _table().scan(ProjectionExpression="id, title, channel, n, created", Limit=200).get("Items", [])
        items.sort(key=lambda i: int(i.get("created", 0)), reverse=True)
        return [{"id": i["id"], "title": i.get("title"), "channel": i.get("channel"), "ingredients": int(i.get("n", 0))}
                for i in items[:50]]
    out = []
    for f in sorted(STORE.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        r = json.loads(f.read_text(encoding="utf-8"))
        out.append({"id": r["id"], "title": r.get("title"), "channel": (r.get("video") or {}).get("channel"),
                    "ingredients": len(r["ingredients"])})
    return out
