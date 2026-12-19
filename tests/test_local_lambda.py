"""The local API Gateway + Lambda emulator runs the real handler with real-shaped events."""
import io
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

from andaaz import local_lambda, service
from tests.test_captions import VTT


def test_event_shape_matches_http_api_v2():
    ev = local_lambda.build_event("POST", "/api/videos?title=Mine", {"content-type": "video/webm"}, b"\x1a\x45")
    assert ev["version"] == "2.0" and ev["rawPath"] == "/api/videos" and ev["isBase64Encoded"]
    assert ev["queryStringParameters"] == {"title": "Mine"} and ev["requestContext"]["http"]["method"] == "POST"


def test_invoke_prints_lambda_report():
    out = io.StringIO()
    resp = local_lambda.invoke(local_lambda.build_event("GET", "/api/health", {}, b""), out=out)
    assert resp["statusCode"] == 200 and json.loads(resp["body"])["ok"]
    log = out.getvalue()
    assert "START RequestId" in log and "REPORT RequestId" in log and "Billed Duration" in log


def test_gateway_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "STORE", tmp_path)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), local_lambda.Gateway)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        req = urllib.request.Request(base + "/api/recipes", data=json.dumps(
            {"vtt": VTT, "url": "https://youtu.be/abcdefghijk", "title": "Halwa"}).encode(),
            headers={"Content-Type": "application/json"})
        r = json.loads(urllib.request.urlopen(req).read())
        assert r["id"] == "abcdefghijk"
        assert "Andaaz Se" in urllib.request.urlopen(base + "/").read().decode()
    finally:
        httpd.shutdown()
