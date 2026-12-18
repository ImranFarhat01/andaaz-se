"""Local demo server (Python standard library only).

    python -m andaaz.server            # then open http://localhost:8000

POST /api/recipes  {"url": "<YouTube link>"}  -> recipe JSON (captions + rules, no AWS needed)
                   {"vtt": "<caption file text>", "url": "...", "title": "..."}  (when caption download is blocked)
GET  /api/recipes                             -> list of saved recipes
GET  /api/recipes/<id>                        -> one recipe
The same request/response shapes are served by API Gateway + Lambda in the CDK stack.
"""
from __future__ import annotations

import json
import mimetypes
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import api as routes

ROOT = Path(__file__).resolve().parent.parent
WEB = (ROOT / "web").resolve()


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, ctype: str = "application/json; charset=utf-8") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")   # always serve the latest page and data
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        if path.startswith("/api/"):
            return self._json(*routes.handle("GET", path))
        f = (WEB / ("index.html" if path in ("", "/") else path.lstrip("/"))).resolve()
        if not f.is_relative_to(WEB) or not f.is_file():
            return self._send(404, b"not found", "text/plain")
        self._send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")

    def do_POST(self) -> None:  # noqa: N802
        n = int(self.headers.get("Content-Length") or 0)
        path = self.path.split("?")[0]
        limit = routes.MAX_VIDEO if path == "/api/videos" else routes.MAX_BODY
        if n > limit:
            return self._json(413, {"error": "Request is too large.", "code": "too_large"})
        from urllib.parse import parse_qs, urlparse
        title = (parse_qs(urlparse(self.path).query).get("title") or [""])[0]
        self._json(*routes.handle("POST", path, self.rfile.read(n), self.headers.get("Content-Type", ""), title))

    def log_message(self, fmt, *args) -> None:
        pass   # andaaz.api logs every request as JSON


def main() -> None:
    port = int(os.environ.get("PORT", "8000"))
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError:
        raise SystemExit(f"Port {port} is already in use: an older copy of the server is probably still running. "
                         "Close that terminal (or press Ctrl+C in it) and start again.") from None
    print(f"Andaaz Se demo (recipe format v{routes.service.VERSION}) on http://localhost:{port}  (Ctrl+C to stop)")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
