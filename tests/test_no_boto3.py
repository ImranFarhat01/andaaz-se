"""The offline path (captions + rules, local Lambda, local server) must run without boto3."""
import subprocess
import sys
from pathlib import Path

CODE = """
import sys
sys.modules['boto3'] = None; sys.modules['botocore'] = None   # make any import fail
import json
from andaaz import handlers, local_lambda, server, service  # noqa: F401
ev = local_lambda.build_event('GET', '/api/health', {}, b'')
assert handlers.api(ev)['statusCode'] == 200
"""


def test_offline_path_needs_no_boto3():
    r = subprocess.run([sys.executable, "-c", CODE], cwd=Path(__file__).resolve().parents[1],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
