"""Local demo API end to end, with the YouTube fetch replaced by a saved caption file."""
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

from andaaz import server, service
from tests.test_captions import VTT


def test_api_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "STORE", tmp_path)

    def fake_fetch(url, out_dir, lang="hi"):
        f = tmp_path / "abcdefghijk.hi.vtt"
        f.write_text(VTT, encoding="utf-8")
        return f, {"id": "abcdefghijk", "title": "Gajar halwa", "channel": "Test", "description": "", "duration": 10}

    monkeypatch.setattr(service, "fetch_captions", fake_fetch)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        req = urllib.request.Request(base + "/api/recipes", data=json.dumps({"url": "https://youtu.be/abcdefghijk"}).encode(),
                                     headers={"Content-Type": "application/json"})
        r = json.loads(urllib.request.urlopen(req).read())
        amounts = {i["key"]: i["amount"] for i in r["ingredients"]}
        assert amounts["carrot"] == 1000 and r["video"]["id"] == "abcdefghijk"
        lst = json.loads(urllib.request.urlopen(base + "/api/recipes").read())
        assert lst[0]["id"] == "abcdefghijk"
        page = urllib.request.urlopen(base + "/").read().decode()
        assert "Andaaz Se" in page
    finally:
        httpd.shutdown()


def test_lambda_handler_with_vtt_body(tmp_path, monkeypatch):
    from andaaz import handlers
    monkeypatch.setattr(service, "STORE", tmp_path)
    ev = {"requestContext": {"http": {"method": "POST"}}, "rawPath": "/api/recipes",
          "body": json.dumps({"vtt": VTT, "url": "https://youtu.be/abcdefghijk", "title": "Halwa"})}
    r = handlers.api(ev)
    assert r["statusCode"] == 200
    body = json.loads(r["body"])
    assert body["id"] == "abcdefghijk" and body["title"] == "Halwa"
    got = handlers.api({"requestContext": {"http": {"method": "GET"}}, "rawPath": "/api/recipes/abcdefghijk"})
    assert json.loads(got["body"])["id"] == "abcdefghijk"
    page = handlers.api({"requestContext": {"http": {"method": "GET"}}, "rawPath": "/"})
    assert "text/html" in page["headers"]["Content-Type"]


def test_old_saved_recipe_is_rebuilt_with_method(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "STORE", tmp_path)
    (tmp_path / "captions").mkdir()
    (tmp_path / "captions" / "abcdefghijk.hi.vtt").write_text(VTT, encoding="utf-8")
    old = {"id": "abcdefghijk", "title": "Old", "ingredients": [], "video": {"id": "abcdefghijk", "title": "Old",
                                                                           "channel": "C"}, "meta": {}}
    (tmp_path / "abcdefghijk.json").write_text(json.dumps(old), encoding="utf-8")

    def no_network(*a, **k):
        raise AssertionError("should rebuild from saved captions")
    monkeypatch.setattr(service, "fetch_captions", no_network)
    r = service.recipe_from_youtube("https://youtu.be/abcdefghijk")
    assert r["meta"]["version"] == service.VERSION and "method" in r and r["video"]["channel"] == "C"
    assert service.recipe_from_youtube("https://youtu.be/abcdefghijk")["meta"]["version"] == service.VERSION
