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
