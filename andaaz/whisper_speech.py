"""Hindi speech to text with open-source Whisper (faster-whisper, MIT licence).

Runs on your laptop for development and inside an AWS Lambda container image
on Day 2 (same code). No Bedrock, no Transcribe, so it works on the AWS Free plan.

Model size (ANDAAZ_WHISPER_MODEL), downloaded once on first run:
"base" (~145 MB, quick to download, rough Hindi), "small" (default, ~480 MB),
"medium" (~1.5 GB, clearly better Hindi, ~3x slower).
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

MODEL_SIZE = os.environ.get("ANDAAZ_WHISPER_MODEL", "small")
# Whisper's "initial prompt" nudges spelling, like a custom vocabulary.
# A word list, not a sentence with numbers: a prompt like "एक कटोरी आटा" makes Whisper copy its
# numbers into short clips ("दो कटोरी" heard as "एक कटोरी").
KITCHEN_PROMPT = ("रसोई के शब्द: कटोरी, चम्मच, छोटी चम्मच, बड़ी चम्मच, चुटकी, मुट्ठी, कप, गिलास, ग्राम, किलो, "
                  "आटा, मैदा, बेसन, घी, तेल, नमक, हल्दी, जीरा, हींग, चीनी, गुड़, दूध, इलायची।")


@lru_cache
def _model(size: str):
    try:
        from faster_whisper import WhisperModel  # imported lazily: heavy, optional
    except ImportError:
        raise SystemExit("Whisper is optional: pip install -r requirements-whisper.txt "
                         "(or use --captions with a YouTube .vtt file)") from None
    cache = os.environ.get("ANDAAZ_WHISPER_DIR")   # e.g. /opt/models inside the Lambda image
    return WhisperModel(size, device="cpu", compute_type="int8", download_root=cache)


def transcribe_whisper(audio: Path, size: str | None = None) -> dict:
    size = size or MODEL_SIZE
    print(f"  Whisper '{size}' on CPU (first run downloads the model)")
    segs, info = _model(size).transcribe(
        str(audio), language="hi", task="transcribe", beam_size=5, vad_filter=True,
        word_timestamps=True, initial_prompt=KITCHEN_PROMPT, condition_on_previous_text=False)
    segments, words = [], []
    for s in segs:
        segments.append({"t": round(s.start, 1), "end": round(s.end, 1), "text": s.text.strip()})
        for w in s.words or []:
            words.append({"w": w.word.strip(), "t": round(w.start, 2), "end": round(w.end, 2),
                          "conf": round(w.probability, 3)})
        print(f"  {int(s.start // 60)}:{int(s.start % 60):02d}  {s.text.strip()[:70]}")
    return {"job": None, "backend": f"whisper:{size}", "language": "hi",
            "text": " ".join(s["text"] for s in segments), "segments": segments, "words": words}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Download the Whisper model once, so the first home video doesn't wait.")
    ap.add_argument("--download", nargs="?", const=MODEL_SIZE, default=MODEL_SIZE, metavar="SIZE",
                    help="tiny | base | small (default) | medium")
    size = ap.parse_args().download
    print(f"Downloading Whisper '{size}' (once; it is cached after this)...")
    _model(size)
    print(f"Ready. Home videos will use Whisper '{size}'. "
          f"Set ANDAAZ_WHISPER_MODEL={size} if you picked a size other than the default.")
