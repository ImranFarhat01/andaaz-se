"""HTTP routes shared by the local server (andaaz.server) and AWS Lambda (andaaz.handlers).

    POST /api/recipes        {"url": "<YouTube link>"}  or  {"vtt": "<caption text>", "url"?, "title"?}
    GET  /api/recipes        recent recipes
    GET  /api/recipes/<id>   one recipe
    GET  /api/health         liveness check

Every response is (status, JSON-able body). Errors are {"error": message, "code": short_code}
and never leak stack traces; details go to the structured log with a request id.
"""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

from . import service
from .log import log

MAX_BODY = 1_500_000       # bytes; a 20-minute caption file is ~100 KB
MAX_VIDEO = 300_000_000    # bytes; a recorded or uploaded clip (local server only; on AWS clips go to S3)
VIDEO_TYPES = {"video/webm": ".webm", "video/mp4": ".mp4", "video/quicktime": ".mov", "video/x-matroska": ".mkv",
               # voice only: a phone call on speaker, a WhatsApp voice note, or the mic-only recorder
               "audio/webm": ".webm", "audio/ogg": ".ogg", "audio/opus": ".opus", "audio/mpeg": ".mp3", "audio/mp3": ".mp3",
               "audio/mp4": ".m4a", "audio/x-m4a": ".m4a", "audio/aac": ".aac", "audio/wav": ".wav", "audio/x-wav": ".wav",
               "audio/wave": ".wav", "audio/flac": ".flac"}
MAX_VTT = 1_000_000        # characters
MAX_URL = 300
MAX_TEXT = 20_000         # characters of a typed or pasted Hindi recipe
MAX_TITLE = 200


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def validate(body) -> dict:
    """Return a clean request dict or raise ApiError(400)."""
    if not isinstance(body, dict):
        raise ApiError(400, "bad_json", "Send a JSON object.")
    url, vtt, title, text = body.get("url", ""), body.get("vtt", ""), body.get("title", ""), body.get("text", "")
    for name, val, limit in (("url", url, MAX_URL), ("vtt", vtt, MAX_VTT), ("title", title, MAX_TITLE), ("text", text, MAX_TEXT)):
        if not isinstance(val, str):
            raise ApiError(400, "bad_field", f"'{name}' must be text.")
        if len(val) > limit:
            raise ApiError(413 if name == "vtt" else 400, "too_long", f"'{name}' is longer than {limit} characters.")
    url, title, text = url.strip(), title.strip(), text.strip()
    if text:
        if not any("\u0900" <= ch <= "\u097f" for ch in text):
            raise ApiError(400, "not_hindi", "Write the recipe in Hindi (देवनागरी), the way you would say it.")
        return {"text": text, "title": title}
    if not url and not vtt:
        raise ApiError(400, "missing_input", "Paste a YouTube link, upload a .vtt caption file, or type the recipe in Hindi.")
    if url:
        try:
            service.video_id(url)
        except ValueError:
            raise ApiError(400, "bad_url", "That doesn't look like a YouTube link.") from None
    if vtt and "-->" not in vtt:
        raise ApiError(400, "bad_vtt", "That file doesn't look like a .vtt or .srt caption file.")
    return {"url": url, "vtt": vtt, "title": title}


def handle(method: str, path: str, raw: bytes | str | None = None, ctype: str = "",
           title: str = "") -> tuple[int, object]:
    rid = uuid.uuid4().hex[:12]
    t0 = time.time()
    status, out = 500, {"error": "Something went wrong on our side.", "code": "internal"}
    try:
        status, out = _route(method, path.split("?")[0].rstrip("/") or "/", raw, ctype, title)
    except ApiError as e:
        status, out = e.status, {"error": e.message, "code": e.code}
    except service.SpeechUnavailable as e:
        status, out = 501, {"error": str(e), "code": "no_speech_to_text"}
    except FileNotFoundError as e:   # video has no Hindi captions
        status, out = 422, {"error": str(e) or "No Hindi captions found.", "code": "no_captions"}
    except Exception as e:  # noqa: BLE001
        name = type(e).__name__
        if name in ("DownloadError", "ExtractorError"):
            status, out = 502, {"error": "YouTube didn't return captions for this video. "
                                         "Download the .vtt with yt-dlp and upload it instead.", "code": "youtube"}
        log("request_failed", "ERROR", rid=rid, method=method, path=path, error=name, detail=str(e)[:500])
    if isinstance(out, dict) and status >= 400:
        out["request_id"] = rid
    log("request", rid=rid, method=method, path=path, status=status, ms=round(1000 * (time.time() - t0)),
        **({"recipe": out.get("id"), "ingredients": len(out.get("ingredients", []))}
           if status == 200 and isinstance(out, dict) and "ingredients" in out else {}))
    return status, out


def _route(method: str, path: str, raw, ctype: str = "", title: str = "") -> tuple[int, object]:
    if path == "/api/health":
        return 200, {"ok": True, "version": service.VERSION}
    if path == "/api/accuracy" and method == "GET":
        f = Path(__file__).resolve().parent.parent / "data" / "eval_summary.json"
        return 200, json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    if path == "/api/videos":
        if method != "POST":
            raise ApiError(405, "method", "Method not allowed.")
        suffix = VIDEO_TYPES.get(ctype.split(";")[0].strip().lower())
        if not suffix:
            raise ApiError(415, "bad_type", "Send a video (webm, mp4, mov, mkv) or a voice recording (mp3, m4a, ogg, opus, wav).")
        if not raw or len(raw) < 1000:
            raise ApiError(400, "empty", "The video is empty.")
        if len(raw) > MAX_VIDEO:
            raise ApiError(413, "too_large", "The video is too large (300 MB max).")
        return 200, service.recipe_from_video(raw if isinstance(raw, bytes) else raw.encode(), suffix, title[:MAX_TITLE])
    if path == "/api/recipes":
        if method == "GET":
            return 200, service.list_recipes()
        if method == "POST":
            if raw and len(raw) > MAX_BODY:
                raise ApiError(413, "too_large", "Request is too large.")
            try:
                body = json.loads(raw or "{}")
            except (ValueError, UnicodeDecodeError):
                raise ApiError(400, "bad_json", "Request body is not valid JSON.") from None
            return 200, service.create(validate(body))
        raise ApiError(405, "method", "Method not allowed.")
    if path.startswith("/api/recipes/") and path.endswith("/captions") and method == "POST":
        rid = path.split("/")[3]
        try:
            body = json.loads(raw or "{}")
        except (ValueError, UnicodeDecodeError):
            raise ApiError(400, "bad_json", "Request body is not valid JSON.") from None
        edits = body.get("edits") if isinstance(body, dict) else None
        if not isinstance(edits, list) or not edits or len(edits) > 200:
            raise ApiError(400, "bad_edits", "Send {\"edits\": [{\"seg\": line number, \"text\": new text}]}.")
        if not service._valid_id(rid):
            raise ApiError(404, "not_found", "No recipe with that id.")
        return 200, service.correct_captions(rid, edits)
    if path.startswith("/api/recipes/") and method == "GET":
        r = service.get_current(path.rsplit("/", 1)[-1])
        if not r:
            raise ApiError(404, "not_found", "No recipe with that id.")
        return 200, r
    raise ApiError(404, "not_found", "Not found.")
