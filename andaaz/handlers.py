"""AWS Lambda entry point behind an API Gateway HTTP API (payload v2). Same routes as the local server."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path

os.environ.setdefault("ANDAAZ_STORE", "/tmp/api")   # Lambda can only write to /tmp

from . import api as routes  # noqa: E402

WEB = Path(__file__).resolve().parent.parent / "web" / "index.html"
HEADERS = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}


def _resp(code: int, body, ctype: str = "application/json; charset=utf-8") -> dict:
    if not isinstance(body, str):
        body = json.dumps(body, ensure_ascii=False)
    return {"statusCode": code, "headers": {"Content-Type": ctype, **HEADERS}, "body": body}


def api(event, context=None) -> dict:
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("rawPath", "/")
    if method == "GET" and path in ("/", "/index.html"):
        return _resp(200, WEB.read_text(encoding="utf-8"), "text/html; charset=utf-8")
    raw = event.get("body")
    if raw and event.get("isBase64Encoded"):
        raw = base64.b64decode(raw)
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    title = (event.get("queryStringParameters") or {}).get("title", "")
    code, out = routes.handle(method, path, raw, headers.get("content-type", ""), title)
    return _resp(code, out)
