"""Hindi speech -> segments with timestamps.

Two backends:
- Amazon Transcribe hi-IN batch job (word timestamps, custom vocabulary). Needs the AWS Paid plan.
- Bedrock speech model (Voxtral Small, In-Region in Sydney) on 20 s chunks. Works on the Free plan;
  timestamps are per chunk (+-10 s).
"""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

from . import aws, llm, media

CHUNK_SECONDS = 20
BLOCKED_CODES = {"AccessDeniedException", "AccessDenied", "SubscriptionRequiredException",
                 "UnrecognizedClientException", "OptInRequired"}


def transcribe_auto(audio: Path, audio_s3_uri_fn, use_vocab: bool = True) -> dict:
    """Pick the backend from ANDAAZ_SPEECH (auto | transcribe | bedrock)."""
    from botocore.exceptions import ClientError  # only needed on the AWS path
    backend = aws.SPEECH_BACKEND
    if backend in ("auto", "transcribe"):
        try:
            return transcribe(audio_s3_uri_fn(), use_vocab=use_vocab)
        except ClientError as e:
            code = e.response.get("Error", {}).get("Code", "")
            if backend == "transcribe" or code not in BLOCKED_CODES:
                raise
            print(f"  ! Amazon Transcribe not available on this account ({code}); using {aws.SPEECH_MODEL_ID} on Bedrock")
    return transcribe_bedrock(audio)


SPEECH_PROMPT = ("Transcribe this Hindi cooking audio exactly as spoken, in Devanagari script. "
                 "Keep numbers and measures as spoken (e.g. दो कटोरी, एक चुटकी, आधा चम्मच). "
                 "Keep English words as spoken. Output only the transcript, nothing else. "
                 "If there is no speech, output an empty line.")


def transcribe_bedrock(audio: Path) -> dict:
    br = aws.client("bedrock-runtime")
    segments = []
    for start, chunk in media.split_audio(audio, audio.parent / "chunks", CHUNK_SECONDS):
        resp = br.converse(
            modelId=aws.SPEECH_MODEL_ID,
            messages=[{"role": "user", "content": [
                {"audio": {"format": "flac", "source": {"bytes": chunk.read_bytes()}}},
                {"text": SPEECH_PROMPT}]}],
            inferenceConfig={"maxTokens": 1000, "temperature": 0})
        llm.record_usage(aws.SPEECH_MODEL_ID, resp.get("usage", {}))
        text = "".join(b.get("text", "") for b in resp["output"]["message"]["content"]).strip()
        if text:
            segments.append({"t": start, "end": start + CHUNK_SECONDS, "text": text})
        print(f"  {int(start // 60)}:{int(start % 60):02d}  {text[:70]}")
    return {"job": None, "backend": "bedrock:" + aws.SPEECH_MODEL_ID, "language": "hi",
            "text": " ".join(s["text"] for s in segments), "segments": segments, "words": []}

VOCAB_NAME = "andaaz-se-kitchen-hi"
VOCAB_FILE = Path(__file__).resolve().parent.parent / "vocab" / "kitchen_hi.txt"


def ensure_vocabulary(wait: bool = True) -> str | None:
    """Create the Hindi kitchen vocabulary once. Returns its name, or None if it is not usable."""
    tr = aws.client("transcribe")
    try:
        state = tr.get_vocabulary(VocabularyName=VOCAB_NAME)["VocabularyState"]
    except tr.exceptions.NotFoundException:
        phrases = [ln.strip() for ln in VOCAB_FILE.read_text(encoding="utf-8").splitlines()
                   if ln.strip() and not ln.startswith("#")]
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
    return {"job": job, "backend": "transcribe", "language": "hi-IN", "text": text, "segments": segments, "words": words}
