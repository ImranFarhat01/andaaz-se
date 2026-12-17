"""Bedrock Converse wrapper for Nova 2 Lite that returns parsed JSON and token usage."""
from __future__ import annotations

import json
import re

from . import aws

USAGE = {"inputTokens": 0, "outputTokens": 0, "calls": 0}


def _extract_json(text: str):
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1).strip()
    for opener, closer in (("[", "]"), ("{", "}")):
        i, j = text.find(opener), text.rfind(closer)
        if i != -1 and j > i:
            try:
                return json.loads(text[i:j + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError(f"model did not return JSON: {text[:300]}")


def converse_json(system: str, content: list[dict], max_tokens: int = 4000, retries: int = 1):
    br = aws.client("bedrock-runtime")
    messages = [{"role": "user", "content": content}]
    last_err = None
    for _ in range(retries + 1):
        resp = br.converse(modelId=aws.MODEL_ID, system=[{"text": system}], messages=messages,
                           inferenceConfig={"maxTokens": max_tokens, "temperature": 0})
        u = resp.get("usage", {})
        USAGE["inputTokens"] += u.get("inputTokens", 0)
        USAGE["outputTokens"] += u.get("outputTokens", 0)
        USAGE["calls"] += 1
        text = "".join(b.get("text", "") for b in resp["output"]["message"]["content"])
        try:
            return _extract_json(text)
        except ValueError as e:
            last_err = e
            messages = messages + [resp["output"]["message"],
                                   {"role": "user", "content": [{"text": "That was not valid JSON. Reply with only the JSON."}]}]
    raise last_err
