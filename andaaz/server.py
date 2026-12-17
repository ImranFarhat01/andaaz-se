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

from . import service

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, ctype: str = "application/json; charset=utf-8") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        if path == "/api/recipes":
            return self._json(200, service.list_recipes())
        if path.startswith("/api/recipes/"):
            r = service.get_recipe(path.rsplit("/", 1)[-1])
            return self._json(200, r) if r else self._json(404, {"error": "not found"})
        f = (WEB / ("index.html" if path in ("", "/") else path.lstrip("/"))).resolve()
        if not str(f).startswith(str(WEB)) or not f.is_file():
            return self._send(404, b"not found", "text/plain")
        self._send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/api/recipes":
            return self._json(404, {"error": "not found"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            return self._json(200, service.create(body))
        except (ValueError, FileNotFoundError) as e:
            return self._json(400, {"error": str(e)})
        except Exception as e:  # noqa: BLE001
            return self._json(500, {"error": f"{type(e).__name__}: {e}"})

    def log_message(self, fmt, *args) -> None:
        print("  " + fmt % args)


def main() -> None:
    port = int(os.environ.get("PORT", "8000"))
    print(f"Andaaz Se demo on http://localhost:{port}  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
