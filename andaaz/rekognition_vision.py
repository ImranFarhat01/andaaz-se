"""Amazon Rekognition Video: what is visible, and when (Free plan, no Bedrock).

Two async jobs on the 480p video in S3:
- StartLabelDetection: objects such as Carrot, Milk, Flour, Bowl, Spoon, with timestamps
- StartTextDetection: amounts written on screen ("200 g", "1 cup")

Output uses the same event shape as the Nova vision step, so fusion code is shared.
"""
from __future__ import annotations

import time

from . import aws
from .ingredients import lookup_ingredient

VESSELS = {"bowl": "katori", "spoon": "chammach", "cup": "cup", "measuring cup": "cup",
           "glass": "glass", "ladle": "ladle", "mug": "cup"}
MIN_CONF = 70.0


def _s3(uri: str) -> dict:
    bucket, key = uri[5:].split("/", 1)
    return {"S3Object": {"Bucket": bucket, "Name": key}}


def _wait(get, job_id: str, key: str, poll: float = 5.0) -> list[dict]:
    items, token = [], None
    while True:
        kw = {"JobId": job_id, "MaxResults": 1000}
        if token:
            kw["NextToken"] = token
        r = get(**kw)
        status = r["JobStatus"]
        if status == "IN_PROGRESS":
            time.sleep(poll)
            continue
        if status == "FAILED":
            raise RuntimeError(f"Rekognition job failed: {r.get('StatusMessage')}")
        items += r.get(key, [])
        token = r.get("NextToken")
        if not token:
            return items


def video_events(video_s3_uri: str) -> list[dict]:
    rk = aws.client("rekognition")
    video = _s3(video_s3_uri)
    lab = rk.start_label_detection(Video=video, MinConfidence=MIN_CONF)["JobId"]
    txt = rk.start_text_detection(Video=video)["JobId"]
    labels = _wait(rk.get_label_detection, lab, "Labels")
    texts = _wait(rk.get_text_detection, txt, "TextDetections")
    return events_from(labels, texts)


def events_from(labels: list[dict], texts: list[dict]) -> list[dict]:
    """First sighting of each food label (+ vessel seen at that moment) and on-screen amount text."""
    by_t: dict[float, list[dict]] = {}
    for item in labels:
        by_t.setdefault(round(item["Timestamp"] / 1000, 1), []).append(item["Label"])
    seen, events = set(), []
    for t in sorted(by_t):
        names = {lab["Name"].lower(): lab.get("Confidence", 0) for lab in by_t[t]}
        vessel = next((VESSELS[n] for n in names if n in VESSELS), "unknown")
        for name, conf in names.items():
            ing = lookup_ingredient(name, cutoff=0.95)
            if not ing or ing.key in seen:
                continue
            seen.add(ing.key)
            # vessel is informational only: a bowl on the counter is not proof of a katori measure
            events.append({"t": t, "ingredient": ing.key, "label": name, "confidence": round(conf, 1),
                           "action": "shown", "vessel": "unknown", "vessel_seen": vessel,
                           "fullness": "unknown", "count": None, "on_screen_text": None})
    shown = set()
    for d in texts:
        td = d.get("TextDetection", {})
        line = td.get("DetectedText", "")
        if td.get("Type") != "LINE" or line in shown:
            continue
        if any(ch.isdigit() for ch in line) and any(u in line.lower() for u in ("g", "kg", "ml", "cup", "tsp", "tbsp", "spoon")):
            shown.add(line)
            events.append({"t": round(d["Timestamp"] / 1000, 1), "ingredient": None, "action": "text",
                           "vessel": "unknown", "fullness": "unknown", "count": None, "on_screen_text": line})
    return sorted(events, key=lambda e: e["t"])
