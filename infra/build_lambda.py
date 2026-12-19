"""Build the Lambda code folder (infra/build/api) without Docker.

Copies the andaaz package, data, vocab and web files, then pip-installs the
pure-Python runtime dependencies (yt-dlp, Powertools for AWS Lambda) next to them. boto3 is already in the
Lambda runtime. Works on Windows, macOS, Linux and CloudShell.

    python infra/build_lambda.py
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "infra" / "build" / "api"
COPY = ["andaaz", "data", "vocab", "web"]


def build() -> Path:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    for name in COPY:
        shutil.copytree(ROOT / name, OUT / name,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "labels"))
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--target", str(OUT),
                    "--platform", "manylinux2014_x86_64", "--only-binary=:all:",
                    "--python-version", "3.12", "yt-dlp", "aws-lambda-powertools"], check=True)
    return OUT


if __name__ == "__main__":
    print(f"built {build()}")
