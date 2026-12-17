"""Offline test: when Transcribe is blocked by the account plan, speech falls back to Bedrock chunks."""
import shutil
import subprocess

import pytest
from botocore.exceptions import ClientError

from andaaz import aws, speech


class FakeBedrock:
    def __init__(self):
        self.calls = 0

    def converse(self, **kw):
        self.calls += 1
        assert kw["messages"][0]["content"][0]["audio"]["format"] == "flac"
        return {"output": {"message": {"content": [{"text": f"दो कटोरी आटा {self.calls}"}]}},
                "usage": {"inputTokens": 100, "outputTokens": 10}}


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_fallback_to_bedrock(tmp_path, monkeypatch):
    audio = tmp_path / "a.flac"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=300", "-t", "45",
                    "-ac", "1", "-ar", "16000", str(audio)], check=True)
    fake = FakeBedrock()
    monkeypatch.setattr(aws, "client", lambda name: fake)
    monkeypatch.setattr(aws, "SPEECH_BACKEND", "auto")

    def blocked(*a, **k):
        raise ClientError({"Error": {"Code": "AccessDeniedException", "Message": "explicit deny in SCP"}}, "StartTranscriptionJob")

    monkeypatch.setattr(speech, "transcribe", blocked)
    out = speech.transcribe_auto(audio, lambda: "s3://x/a.flac")
    assert out["backend"].startswith("bedrock:")
    assert [s["t"] for s in out["segments"]] == [0.0, 20.0, 40.0]
    assert fake.calls == 3
