"""Bedrock Converse wrapper for Nova 2 Lite that returns parsed JSON and token usage."""
from __future__ import annotations

import json
import re

from . import aws

USAGE = {"inputTokens": 0, "outputTokens": 0, "calls": 0}
# USD per 1K tokens (on-demand, approximate; check the Bedrock pricing page)
PRICES = {
    "amazon.nova-lite-v1:0": (0.00006, 0.00024),
    "nova-2-lite": (0.00033, 0.00275),
    "mistral.voxtral-small-24b-2507": (0.0001, 0.0003),
}
COST = {"usd": 0.0}


def _price(model_id: str) -> tuple[float, float]:
    for k, v in PRICES.items():
        if k in model_id:
            return v
    return (0.0003, 0.0025)


def record_usage(model_id: str, usage: dict) -> None:
    i, o = usage.get("inputTokens", 0), usage.get("outputTokens", 0)
    USAGE["inputTokens"] += i
    USAGE["outputTokens"] += o
    USAGE["calls"] += 1
    pin, pout = _price(model_id)
    COST["usd"] += i / 1000 * pin + o / 1000 * pout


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
        record_usage(aws.MODEL_ID, resp.get("usage", {}))
        text = "".join(b.get("text", "") for b in resp["output"]["message"]["content"])
        try:
            return _extract_json(text)
        except ValueError as e:
            last_err = e
            messages = messages + [resp["output"]["message"],
                                   {"role": "user", "content": [{"text": "That was not valid JSON. Reply with only the JSON."}]}]
    raise last_err
