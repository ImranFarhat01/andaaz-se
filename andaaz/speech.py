"""Amazon Transcribe, Hindi (hi-IN), batch job -> words and segments with timestamps."""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

from . import aws

VOCAB_NAME = "andaaz-se-kitchen-hi"
VOCAB_FILE = Path(__file__).resolve().parent.parent / "vocab" / "kitchen_hi.txt"


def ensure_vocabulary(wait: bool = True) -> str | None:
    """Create the Hindi kitchen vocabulary once. Returns its name, or None if it is not usable."""
    tr = aws.client("transcribe")
    try:
        state = tr.get_vocabulary(VocabularyName=VOCAB_NAME)["VocabularyState"]
    except tr.exceptions.NotFoundException:
        phrases = [l.strip() for l in VOCAB_FILE.read_text(encoding="utf-8").splitlines()
                   if l.strip() and not l.startswith("#")]
        tr.create_vocabulary(VocabularyName=VOCAB_NAME, LanguageCode="hi-IN", Phrases=phrases)
        state = "PENDING"
    while wait and state == "PENDING":
        time.sleep(5)
        state = tr.get_vocabulary(VocabularyName=VOCAB_NAME)["VocabularyState"]
    if state == "FAILED":
        reason = tr.get_vocabulary(VocabularyName=VOCAB_NAME).get("FailureReason")
        print(f"  ! custom vocabulary failed ({reason}); continuing without it")
        return None
    return VOCAB_NAME if state == "READY" else None


def transcribe(audio_s3_uri: str, use_vocab: bool = True, poll: float = 5.0) -> dict:
    tr = aws.client("transcribe")
    job = f"andaaz-{uuid.uuid4().hex[:12]}"
    bucket = aws.bucket_name()
    settings = {"ShowSpeakerLabels": False}
    vocab = ensure_vocabulary() if use_vocab else None
    if vocab:
        settings["VocabularyName"] = vocab
    tr.start_transcription_job(
        TranscriptionJobName=job, LanguageCode="hi-IN", MediaFormat="flac",
        Media={"MediaFileUri": audio_s3_uri}, OutputBucketName=bucket,
        OutputKey=f"transcripts/{job}.json", Settings=settings)
    while True:
        j = tr.get_transcription_job(TranscriptionJobName=job)["TranscriptionJob"]
        if j["TranscriptionJobStatus"] in ("COMPLETED", "FAILED"):
            break
        time.sleep(poll)
    if j["TranscriptionJobStatus"] == "FAILED":
        raise RuntimeError(f"Transcribe failed: {j.get('FailureReason')}")
    body = aws.client("s3").get_object(Bucket=bucket, Key=f"transcripts/{job}.json")["Body"].read()
    return parse(json.loads(body), job)


def parse(raw: dict, job: str = "") -> dict:
    """Keep only what we need: full text, words, and ~sentence segments, all with seconds."""
    res = raw["results"]
    words = []
    for it in res.get("items", []):
        if it.get("type") != "pronunciation":
            continue
        alt = it["alternatives"][0]
        words.append({"w": alt["content"], "t": float(it["start_time"]), "end": float(it["end_time"]),
                      "conf": float(alt.get("confidence", 0) or 0)})
    segments = []
    for seg in res.get("audio_segments", []) or []:
        segments.append({"t": round(float(seg["start_time"]), 1), "end": round(float(seg["end_time"]), 1),
                         "text": seg["transcript"]})
    if not segments and words:   # older output without audio_segments: 8 s windows
        cur, start = [], words[0]["t"]
        for w in words:
            if w["t"] - start > 8 and cur:
                segments.append({"t": round(start, 1), "end": round(cur[-1]["end"], 1), "text": " ".join(x["w"] for x in cur)})
                cur, start = [], w["t"]
            cur.append(w)
        if cur:
            segments.append({"t": round(start, 1), "end": round(cur[-1]["end"], 1), "text": " ".join(x["w"] for x in cur)})
    text = res["transcripts"][0]["transcript"] if res.get("transcripts") else ""
    return {"job": job, "language": "hi-IN", "text": text, "segments": segments, "words": words}
