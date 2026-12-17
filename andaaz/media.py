"""ffmpeg: shrink the video for Nova and pull out audio for Transcribe."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise SystemExit("ffmpeg not found. Install it (winget install ffmpeg / brew install ffmpeg / apt install ffmpeg).")
    return exe


def duration_sec(path: Path) -> float:
    probe = shutil.which("ffprobe")
    if not probe:
        return 0.0
    out = subprocess.run([probe, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(json.loads(out)["format"]["duration"])


def normalize_video(src: Path, dst: Path, max_minutes: int = 15) -> Path:
    """480p, 15 fps, H.264, no audio. Small enough to send inline to Nova for short clips."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([_ffmpeg(), "-y", "-loglevel", "error", "-i", str(src), "-t", str(max_minutes * 60),
                    "-vf", "scale=-2:480,fps=15", "-c:v", "libx264", "-preset", "veryfast", "-crf", "30",
                    "-an", "-movflags", "+faststart", str(dst)], check=True)
    return dst


def extract_audio(src: Path, dst: Path, max_minutes: int = 15) -> Path:
    """16 kHz mono FLAC, what Transcribe likes best."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([_ffmpeg(), "-y", "-loglevel", "error", "-i", str(src), "-t", str(max_minutes * 60),
                    "-vn", "-ac", "1", "-ar", "16000", "-c:a", "flac", str(dst)], check=True)
    return dst
