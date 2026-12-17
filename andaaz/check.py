"""Check that this AWS account can reach every service Andaaz Se needs.

    python -m andaaz.check
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from botocore.exceptions import ClientError, NoCredentialsError

from . import aws


def _try(name: str, fn) -> bool:
    try:
        detail = fn()
        print(f"  OK    {name}{'  ' + detail if detail else ''}")
        return True
    except NoCredentialsError:
        print(f"  FAIL  {name}: no AWS credentials. Run `aws login` first.")
    except ClientError as e:
        err = e.response.get("Error", {})
        print(f"  FAIL  {name}: {err.get('Code')}: {err.get('Message')}")
    except Exception as e:  # noqa: BLE001
        print(f"  FAIL  {name}: {type(e).__name__}: {e}")
    return False


def _hello(model_id: str):
    def call():
        r = aws.client("bedrock-runtime").converse(
            modelId=model_id, messages=[{"role": "user", "content": [{"text": "Reply with the single word: namaste"}]}],
            inferenceConfig={"maxTokens": 10, "temperature": 0})
        return "replied: " + "".join(b.get("text", "") for b in r["output"]["message"]["content"]).strip()[:30]
    return call


def _rekognition():
    with tempfile.TemporaryDirectory() as d:
        img = Path(d) / "test.jpg"
        subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                        "testsrc=size=640x480", "-frames:v", "1", str(img)], check=True)
        r = aws.client("rekognition").detect_labels(Image={"Bytes": img.read_bytes()}, MaxLabels=3)
    return "labels: " + ", ".join(l["Name"] for l in r["Labels"]) if r["Labels"] else "works (no labels on test image)"


def _whisper():
    import faster_whisper  # noqa: F401
    return "faster-whisper installed (model downloads on first pipeline run)"


def main() -> None:
    print(f"Region {aws.REGION}\n")
    print("Free engine (default, no Bedrock):")
    _try("ffmpeg", lambda: shutil.which("ffmpeg") or (_ for _ in ()).throw(RuntimeError("not on PATH")))
    w = _try("Whisper (local speech)", _whisper)
    ok = _try("credentials (STS)", lambda: f"account {aws.account_id()}")
    if not ok:
        print("\nWithout AWS you can still run: python -m andaaz.pipeline clip.mp4 --no-aws" if w else "")
        return
    s3 = _try("S3 working bucket", aws.ensure_bucket)
    rk = _try("Amazon Rekognition", _rekognition)
    print("  => free engine", "READY" if (w and s3 and rk) else "NOT ready (see FAIL lines)")

    print(f"\nBedrock engine (video/fusion {aws.MODEL_ID}, speech {aws.SPEECH_MODEL_ID}):")
    _try(f"Bedrock {aws.MODEL_ID}", _hello(aws.MODEL_ID))
    _try(f"Bedrock {aws.SPEECH_MODEL_ID}", _hello(aws.SPEECH_MODEL_ID))
    print("  -- optional upgrades (FAIL here is fine) --")
    geo = {"us": "us", "eu": "eu", "ap": "apac"}.get(aws.REGION[:2], "us")
    for m in ("amazon.nova-pro-v1:0", f"{geo}.amazon.nova-2-lite-v1:0", "global.amazon.nova-2-lite-v1:0"):
        _try(f"Bedrock {m}", _hello(m))
    t = _try("Amazon Transcribe",
             lambda: f"{len(aws.client('transcribe').list_transcription_jobs(MaxResults=1).get('TranscriptionJobSummaries', []))} recent jobs")
    print("\nSpeech will use", "Amazon Transcribe." if t else f"{aws.SPEECH_MODEL_ID} on Bedrock (Transcribe blocked).")


if __name__ == "__main__":
    main()
