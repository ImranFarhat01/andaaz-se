"""AWS Lambda entry point behind an API Gateway HTTP API (payload v2). Same routes as the local server.

Uses Powertools for AWS Lambda (Python), AWS's open-source toolkit, for structured JSON logs with the
Lambda context and for CloudWatch Embedded Metric Format metrics (RecipesCreated, IngredientsFound,
CaptionFixes). Without the package installed, the handler still works and logs plain JSON.
"""
from __future__ import annotations

import base64
import json
import os
import warnings
from pathlib import Path

os.environ.setdefault("ANDAAZ_STORE", "/tmp/api")   # Lambda can only write to /tmp
os.environ.setdefault("POWERTOOLS_SERVICE_NAME", "andaaz-se")
os.environ.setdefault("POWERTOOLS_METRICS_NAMESPACE", "AndaazSe")

from . import api as routes  # noqa: E402

warnings.filterwarnings("ignore", message="No application metrics to publish")   # GET requests add none

try:   # Powertools for AWS Lambda (MIT-0), ~1 MB, pure Python
    from aws_lambda_powertools import Logger, Metrics
    from aws_lambda_powertools.metrics import MetricUnit
    logger, metrics = Logger(), Metrics()
except ImportError:          # pragma: no cover - exercised only when the package is missing
    logger = metrics = MetricUnit = None

WEB = Path(__file__).resolve().parent.parent / "web" / "index.html"
HEADERS = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "strict-origin-when-cross-origin"}


def _resp(code: int, body, ctype: str = "application/json; charset=utf-8") -> dict:
    if not isinstance(body, str):
        body = json.dumps(body, ensure_ascii=False)
    return {"statusCode": code, "headers": {"Content-Type": ctype, **HEADERS}, "body": body}


def _record(method: str, path: str, code: int, out) -> None:
    """Business metrics in CloudWatch EMF, plus one structured log line per recipe."""
    if not metrics or code != 200 or method != "POST" or not isinstance(out, dict):
        return
    if path in ("/api/recipes", "/api/videos"):
        metrics.add_metric(name="RecipesCreated", unit=MetricUnit.Count, value=1)
        metrics.add_metric(name="IngredientsFound", unit=MetricUnit.Count, value=len(out.get("ingredients", [])))
        with_amount = sum(1 for i in out.get("ingredients", []) if i.get("amount") is not None)
        metrics.add_metric(name="AmountsGiven", unit=MetricUnit.Count, value=with_amount)
        logger.info("recipe created", extra={"recipe": out.get("id"), "ingredients": len(out.get("ingredients", [])),
                                             "amounts": with_amount, "steps": len(out.get("method") or [])})
    elif path.endswith("/captions"):
        metrics.add_metric(name="CaptionFixes", unit=MetricUnit.Count, value=1)


def _handle(event, context=None) -> dict:
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("rawPath", "/")
    if method == "GET" and path in ("/", "/index.html"):
        return _resp(200, WEB.read_text(encoding="utf-8"), "text/html; charset=utf-8")
    raw = event.get("body")
    if raw and event.get("isBase64Encoded"):
        raw = base64.b64decode(raw)
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    title = (event.get("queryStringParameters") or {}).get("title", "")
    code, out = routes.handle(method, path, raw, headers.get("content-type", ""), title)
    _record(method, path, code, out)
    return _resp(code, out)


class LocalContext:
    """The Lambda context object, for running the handler outside Lambda (tests, andaaz.local_lambda)."""

    def __init__(self, request_id: str = "local", timeout_s: int = 29, memory_mb: int = 512):
        import time
        self.function_name = os.environ.get("AWS_LAMBDA_FUNCTION_NAME", "AndaazSe-Api-local")
        self.function_version = "$LATEST"
        self.memory_limit_in_mb = memory_mb
        self.invoked_function_arn = f"arn:aws:lambda:us-east-1:000000000000:function:{self.function_name}"
        self.aws_request_id = request_id
        self.log_group_name = f"/aws/lambda/{self.function_name}"
        self.log_stream_name = "local"
        self._deadline = time.time() + timeout_s

    def get_remaining_time_in_millis(self) -> int:
        import time
        return max(0, int((self._deadline - time.time()) * 1000))


_wrapped = (logger.inject_lambda_context(clear_state=True)(metrics.log_metrics(_handle))
            if logger and metrics else _handle)


def api(event, context=None) -> dict:
    """Lambda handler (andaaz.handlers.api)."""
    return _wrapped(event, context or LocalContext())
