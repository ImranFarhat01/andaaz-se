"""Fetch a YouTube video's Hindi captions (a few KB) with yt-dlp. No video download."""
from __future__ import annotations

import re
from pathlib import Path

_ID = re.compile(r"(?:v=|youtu\.be/|shorts/|embed/)([A-Za-z0-9_-]{11})")


def video_id(url: str) -> str:
    m = _ID.search(url)
    if not m:
        raise ValueError("not a YouTube link")
    return m.group(1)


def fetch_captions(url: str, out_dir: Path, lang: str = "hi") -> tuple[Path, dict]:
    """Returns (path to .vtt, info with title/channel/description). Prefers uploader captions over auto ones."""
    import yt_dlp

    vid = video_id(url)
    out_dir.mkdir(parents=True, exist_ok=True)
    opts = {"skip_download": True, "writesubtitles": True, "writeautomaticsub": True,
            "subtitleslangs": [lang], "subtitlesformat": "vtt", "quiet": True, "no_warnings": True, "socket_timeout": 15, "retries": 2,
            "outtmpl": str(out_dir / f"{vid}.%(ext)s")}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=True)
    vtt = out_dir / f"{vid}.{lang}.vtt"
    if not vtt.exists():
        raise FileNotFoundError("this video has no Hindi captions")
    meta = {"id": vid, "title": info.get("title"), "channel": info.get("channel") or info.get("uploader"),
            "description": info.get("description", ""), "duration": info.get("duration")}
    return vtt, meta
