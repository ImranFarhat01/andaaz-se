"""The Lambda path as it runs on AWS: DynamoDB storage (an in-memory stand-in), API Gateway v2 events."""
import base64
import json

import pytest

from andaaz import handlers, service
from tests.test_captions import VTT


class FakeTable:
    """Just the three DynamoDB calls the API's IAM policy allows: GetItem, PutItem, Scan."""

    def __init__(self):
        self.items = {}

    def put_item(self, Item):
        assert len(json.dumps({k: v for k, v in Item.items() if k != "bodyz"})) + len(Item.get("bodyz", b"")) < 400_000
        self.items[Item["id"]] = dict(Item)

    def get_item(self, Key):
        item = self.items.get(Key["id"])
        return {"Item": item} if item else {}

    def scan(self, **kw):
        return {"Items": list(self.items.values())}


@pytest.fixture
def aws(tmp_path, monkeypatch):
    table = FakeTable()
    monkeypatch.setattr(service, "TABLE", "Recipes")
    monkeypatch.setattr(service, "_table", lambda: table)
    monkeypatch.setattr(service, "STORE", tmp_path)          # Lambda's /tmp
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "AndaazSe-Api")
    monkeypatch.setenv("LAMBDA_TASK_ROOT", "/var/task")
    return table


def call(method, path, body=None, headers=None, query=None, b64=False):
    ev = {"requestContext": {"http": {"method": method}}, "rawPath": path, "headers": headers or {}}
    if query:
        ev["queryStringParameters"] = query
    if body is not None:
        ev["body"], ev["isBase64Encoded"] = (base64.b64encode(body).decode(), True) if b64 else (body, False)
    r = handlers.api(ev)
    return r["statusCode"], json.loads(r["body"]) if "json" in r["headers"]["Content-Type"] else r["body"]


def test_recipe_is_stored_compressed_and_listed(aws):
    code, r = call("POST", "/api/recipes", json.dumps({"vtt": VTT, "url": "https://youtu.be/abcdefghijk", "title": "Halwa"}),
                   {"Content-Type": "application/json"})
    assert code == 200 and r["id"] == "abcdefghijk"
    assert "bodyz" in aws.items["abcdefghijk"] and "body" not in aws.items["abcdefghijk"]
    code, lst = call("GET", "/api/recipes")
    assert lst[0]["id"] == "abcdefghijk" and lst[0]["steps"] == len(r["method"])


def test_caption_fix_works_without_local_files(aws, tmp_path):
    call("POST", "/api/recipes", json.dumps({"vtt": VTT, "url": "https://youtu.be/abcdefghijk"}))
    for f in tmp_path.rglob("*"):                          # a new Lambda instance has an empty /tmp
        if f.is_file():
            f.unlink()
    seg = 0
    text = service.get_recipe("abcdefghijk")["transcript"]["segments"][seg]["text"] + " एक चम्मच घी"
    code, r = call("POST", "/api/recipes/abcdefghijk/captions", json.dumps({"edits": [{"seg": seg, "text": text}]}))
    assert code == 200 and r["meta"]["corrected_lines"] == 1


def test_old_format_rebuilds_from_stored_transcript(aws):
    call("POST", "/api/recipes", json.dumps({"vtt": VTT, "url": "https://youtu.be/abcdefghijk"}))
    r = service.get_recipe("abcdefghijk")
    r["meta"]["version"] = 1
    service._save(r)
    code, fresh = call("GET", "/api/recipes/abcdefghijk")
    assert code == 200 and fresh["meta"]["version"] == service.VERSION


def test_accuracy_and_health(aws):
    assert call("GET", "/api/health")[1]["version"] == service.VERSION
    code, acc = call("GET", "/api/accuracy")
    assert code == 200 and acc


def test_recorded_video_on_lambda_explains_itself(aws, monkeypatch):
    import builtins
    real = builtins.__import__

    def no_whisper(name, *a, **k):
        if "whisper" in name:
            raise ImportError(name)
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", no_whisper)
    monkeypatch.setattr("andaaz.media.extract_audio", lambda v, a: a)
    code, r = call("POST", "/api/videos", b"\x1aE\xdf\xa3" + b"x" * 2000, {"Content-Type": "video/webm"}, {"title": "Mine"}, b64=True)
    assert code == 501 and "Transcribe" in r["error"] and "YouTube" in r["error"]
