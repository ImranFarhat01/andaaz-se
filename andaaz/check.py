"""Check that this AWS account can reach every service Andaaz Se needs.

    python -m andaaz.check
"""
from __future__ import annotations

import shutil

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


def _optional(name: str, fn) -> bool:
    try:
        print(f"  OK    {name}  {fn()}")
        return True
    except Exception as e:  # noqa: BLE001
        print(f"  SKIP  {name}: {type(e).__name__} (fine in CloudShell; only needed on your laptop)")
        return False


def _hello(model_id: str):
    def call():
        r = aws.client("bedrock-runtime").converse(
            modelId=model_id, messages=[{"role": "user", "content": [{"text": "Reply with the single word: namaste"}]}],
            inferenceConfig={"maxTokens": 10, "temperature": 0})
        return "replied: " + "".join(b.get("text", "") for b in r["output"]["message"]["content"]).strip()[:30]
    return call


def _test_png(w: int = 320, h: int = 240) -> bytes:
    """A small striped PNG built in pure Python (no ffmpeg/PIL needed, works in CloudShell)."""
    import struct
    import zlib
    rows = b"".join(b"\x00" + b"".join(bytes((x * 255 // w, y * 255 // h, 128)) for x in range(w))
                    for y in range(h))
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def _rekognition():
    r = aws.client("rekognition").detect_labels(Image={"Bytes": _test_png()}, MaxLabels=3)
    return "labels: " + ", ".join(lab["Name"] for lab in r["Labels"]) if r["Labels"] else "works (no labels on test image)"


def _whisper():
    import faster_whisper  # noqa: F401
    return "faster-whisper installed (model downloads on first pipeline run)"


def main() -> None:
    print(f"Region {aws.REGION}\n")
    print("Free engine (default, no Bedrock):")
    _optional("ffmpeg", lambda: shutil.which("ffmpeg") or (_ for _ in ()).throw(RuntimeError("not on PATH")))
    w = _optional("Whisper (local speech)", _whisper)
    ok = _try("credentials (STS)", lambda: f"account {aws.account_id()}")
    if not ok:
        print("\nWithout AWS you can still run: python -m andaaz.pipeline clip.mp4 --no-aws" if w else "")
        return
    s3 = _try("S3 working bucket", aws.ensure_bucket)
    rk = _try("Amazon Rekognition", _rekognition)
    print("  => AWS side of free engine", "READY" if (s3 and rk) else "NOT ready (see FAIL lines)")

    print(f"\nBedrock engine (video/fusion {aws.MODEL_ID}, speech {aws.SPEECH_MODEL_ID}):")
    _try(f"Bedrock {aws.MODEL_ID}", _hello(aws.MODEL_ID))
    _try(f"Bedrock {aws.SPEECH_MODEL_ID}", _hello(aws.SPEECH_MODEL_ID))
    print("  -- optional upgrades (FAIL here is fine) --")
    geo = {"us": "us", "eu": "eu", "ap": "apac"}.get(aws.REGION[:2], "us")
    for m in ("amazon.nova-pro-v1:0", f"{geo}.amazon.nova-2-lite-v1:0", "global.amazon.nova-2-lite-v1:0"):
        _try(f"Bedrock {m}", _hello(m))
    def _jobs() -> str:
        r = aws.client("transcribe").list_transcription_jobs(MaxResults=1)
        return f"{len(r.get('TranscriptionJobSummaries', []))} recent jobs"
    t = _try("Amazon Transcribe", _jobs)
    print("\nSpeech will use", "Amazon Transcribe." if t else f"{aws.SPEECH_MODEL_ID} on Bedrock (Transcribe blocked).")


if __name__ == "__main__":
    main()
