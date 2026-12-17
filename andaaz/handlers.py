"""AWS Lambda entry point behind an API Gateway HTTP API (payload v2). Same routes as the local server."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path

os.environ.setdefault("ANDAAZ_STORE", "/tmp/api")   # Lambda can only write to /tmp

from . import service  # noqa: E402

WEB = Path(__file__).resolve().parent.parent / "web" / "index.html"


def _resp(code: int, body, ctype: str = "application/json; charset=utf-8") -> dict:
    if not isinstance(body, str):
        body = json.dumps(body, ensure_ascii=False)
    return {"statusCode": code, "headers": {"Content-Type": ctype}, "body": body}


def api(event, context=None) -> dict:
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("rawPath", "/")
    try:
        if method == "GET" and path in ("/", "/index.html"):
            return _resp(200, WEB.read_text(encoding="utf-8"), "text/html; charset=utf-8")
        if path == "/api/recipes" and method == "GET":
            return _resp(200, service.list_recipes())
        if path == "/api/recipes" and method == "POST":
            raw = event.get("body") or "{}"
            if event.get("isBase64Encoded"):
                raw = base64.b64decode(raw).decode("utf-8")
            return _resp(200, service.create(json.loads(raw)))
        if path.startswith("/api/recipes/") and method == "GET":
            r = service.get_recipe(path.rsplit("/", 1)[-1])
            return _resp(200, r) if r else _resp(404, {"error": "not found"})
        return _resp(404, {"error": "not found"})
    except (ValueError, FileNotFoundError) as e:
        return _resp(400, {"error": str(e)})
    except Exception as e:  # noqa: BLE001
        print(f"ERROR {type(e).__name__}: {e}")
        return _resp(500, {"error": "internal error"})
