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


def test_video_upload_validation_and_no_whisper(monkeypatch):
    assert api.handle("POST", "/api/videos", b"x" * 2000, "text/plain")[0] == 415
    assert api.handle("POST", "/api/videos", b"", "video/webm")[0] == 400
    assert api.handle("GET", "/api/videos")[0] == 405

    def no_whisper(*a, **k):
        raise service.SpeechUnavailable("speech-to-text isn't set up")
    monkeypatch.setattr(service, "recipe_from_video", no_whisper)
    status, out = api.handle("POST", "/api/videos", b"x" * 2000, "video/webm")
    assert status == 501 and out["code"] == "no_speech_to_text"


def test_recorded_video_goes_through_whisper(monkeypatch):
    import andaaz.whisper_speech as ws
    from andaaz import media
    monkeypatch.setattr(media, "extract_audio", lambda src, dst, **k: dst)
    monkeypatch.setattr(ws, "transcribe_whisper", lambda audio, size=None: {"segments": [
        {"t": 1.0, "end": 4.0, "text": "आधा किलो गाजर लेंगे"}, {"t": 5.0, "end": 8.0, "text": "चार चम्मच घी डालें"}]})
    status, r = api.handle("POST", "/api/videos", b"v" * 5000, "video/webm", "Mummy ka halwa")
    assert status == 200 and r["id"].startswith("rec-") and r["title"] == "Mummy ka halwa"
    assert {i["key"] for i in r["ingredients"]} == {"carrot", "ghee"} and r["meta"]["speech"] == "whisper"


def test_voice_only_recording_is_accepted(monkeypatch):
    """No kitchen? A phone call on speaker or a WhatsApp voice note goes through the same path."""
    import andaaz.whisper_speech as ws
    from andaaz import media
    monkeypatch.setattr(media, "extract_audio", lambda src, dst, **k: dst)
    monkeypatch.setattr(ws, "transcribe_whisper", lambda audio, size=None: {"segments": [
        {"t": 1.0, "end": 4.0, "text": "दो कटोरी आटा और एक चम्मच घी"}]})
    for ctype in ("audio/webm", "audio/ogg", "audio/mpeg", "audio/x-m4a"):
        status, r = api.handle("POST", "/api/videos", ctype.encode() * 400, ctype, "Nani ki roti")
        assert status == 200 and {i["key"] for i in r["ingredients"]} >= {"atta", "ghee"}, ctype


def test_typed_hindi_recipe(tmp_path, monkeypatch):
    """A recipe typed in Hindi goes through the same parser and step builder, with no speech-to-text."""
    from andaaz import service
    monkeypatch.setattr(service, "STORE", tmp_path)
    text = ("दो कटोरी आटा लो, उसमें एक चुटकी नमक और थोड़ा सा घी डालो, और आटा गूंध लो।\n"
            "फिर तीन उबले हुए आलू मैश करो। अब पराठा बेलो और तवे पर घी लगाकर सेंक लो।")
    status, r = api.handle("POST", "/api/recipes", json.dumps({"text": text, "title": "आलू पराठा"}), "application/json")
    assert status == 200 and r["id"].startswith("txt-") and r["meta"]["speech"] == "typed"
    got = {i["key"]: i for i in r["ingredients"]}
    assert got["atta"]["amount"] and got["potato"]["quantity"] == 3 and got["ghee"]["ask"]
    assert len(r["method"]) == 3 and "पराठा को भूनें" in r["method"][2]["plain_hi"]
    assert api.handle("GET", f"/api/recipes/{r['id']}")[0] == 200
    assert api.handle("POST", "/api/recipes", json.dumps({"text": "2 cup atta"}), "application/json")[1]["code"] == "not_hindi"
