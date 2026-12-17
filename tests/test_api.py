"""Input validation and error shapes of the shared HTTP routes."""
import json

import pytest

from andaaz import api, service
from tests.test_captions import VTT


@pytest.fixture(autouse=True)
def _store(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "STORE", tmp_path)


def post(body):
    return api.handle("POST", "/api/recipes", body if isinstance(body, (bytes, str)) else json.dumps(body))


@pytest.mark.parametrize("body, status, code", [
    (b"{not json", 400, "bad_json"),
    ([], 400, "bad_json"),
    ({}, 400, "missing_input"),
    ({"url": "https://example.com/x"}, 400, "bad_url"),
    ({"url": 5}, 400, "bad_field"),
    ({"vtt": "hello"}, 400, "bad_vtt"),
    ({"vtt": "-->" + "x" * (api.MAX_VTT + 1)}, 413, "too_long"),
    ({"url": "https://youtu.be/" + "a" * 400}, 400, "too_long"),
])
def test_rejects_bad_input(body, status, code):
    got, out = post(body)
    assert (got, out["code"]) == (status, code)
    assert out["error"] and out["request_id"]


def test_upload_vtt_gets_stable_id():
    s1, r1 = post({"vtt": VTT})
    s2, r2 = post({"vtt": VTT})
    assert s1 == s2 == 200 and r1["id"] == r2["id"] and r1["id"].startswith("upload-")


def test_no_captions_is_422(monkeypatch):
    def none(url, out_dir, lang="hi"):
        raise FileNotFoundError("this video has no Hindi captions")
    monkeypatch.setattr(service, "fetch_captions", none)
    status, out = post({"url": "https://youtu.be/abcdefghijk"})
    assert status == 422 and out["code"] == "no_captions"


def test_youtube_block_is_502_and_crash_is_500(monkeypatch):
    class DownloadError(Exception):
        pass

    def blocked(url, out_dir, lang="hi"):
        raise DownloadError("Sign in to confirm you're not a bot")
    monkeypatch.setattr(service, "fetch_captions", blocked)
    status, out = post({"url": "https://youtu.be/abcdefghijk"})
    assert status == 502 and out["code"] == "youtube"

    def boom(url, out_dir, lang="hi"):
        raise RuntimeError("secret internal detail")
    monkeypatch.setattr(service, "fetch_captions", boom)
    status, out = post({"url": "https://youtu.be/bbcdefghijk"})
    assert status == 500 and "secret" not in out["error"]


def test_routes():
    assert api.handle("GET", "/api/health") == (200, {"ok": True, "version": service.VERSION})
    assert api.handle("GET", "/api/recipes/nope")[0] == 404
    assert api.handle("GET", "/api/recipes/../../etc")[0] == 404
    assert api.handle("DELETE", "/api/recipes")[0] == 405
