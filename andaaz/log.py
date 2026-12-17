"""One JSON object per line, so CloudWatch Logs Insights can filter and chart fields."""
from __future__ import annotations

import json
import sys
import time


def log(event: str, level: str = "INFO", **fields) -> None:
    rec = {"ts": round(time.time(), 3), "level": level, "event": event, **fields}
    print(json.dumps(rec, ensure_ascii=False, default=str), file=sys.stderr if level == "ERROR" else sys.stdout,
          flush=True)
