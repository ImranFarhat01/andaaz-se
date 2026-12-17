"""Use a video's existing subtitles (YouTube auto-captions, .vtt or .srt) as the transcript.

Fastest way to a first result: no Whisper download, no AWS. Get Hindi captions with
    yt-dlp --write-auto-subs --sub-langs hi --skip-download -o clip URL
which writes clip.hi.vtt.
"""
from __future__ import annotations

import re
from pathlib import Path

_TIME = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})\s+-->\s+(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})")
_TAG = re.compile(r"<[^>]+>")


def _sec(h, m, s, ms) -> float:
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def parse_captions(path: Path) -> dict:
    text = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    segments: list[dict] = []
    recent: list[str] = []   # YouTube "rolling" captions repeat the previous line in the next cue
    for block in re.split(r"\n\s*\n", text):
        lines = block.strip().split("\n")
        for i, line in enumerate(lines):
            m = _TIME.search(line)
            if not m:
                continue
            start, end = _sec(*m.groups()[:4]), _sec(*m.groups()[4:])
            for raw in lines[i + 1:]:
                body = " ".join(_TAG.sub("", raw).split())
                if not body or body in recent:
                    continue
                segments.append({"t": round(start, 1), "end": round(end, 1), "text": body})
                recent = (recent + [body])[-3:]
            break
    return {"job": None, "backend": f"captions:{path.name}", "language": "hi",
            "text": " ".join(s["text"] for s in segments), "segments": segments, "words": []}
