"""Small AWS helpers: config, clients, S3 bucket."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

# New-style AWS "Free plan" projects are pinned to one Region (India -> Sydney, ap-southeast-2)
# and block every cross-Region feature, including Bedrock inference profiles (us./apac./global.).
# So the defaults below are models with In-Region endpoints in ap-southeast-2.
REGION = os.environ.get("ANDAAZ_REGION") or os.environ.get("AWS_REGION") or "ap-southeast-2"

# Video understanding + fusion. Nova Lite reads video and runs In-Region in Sydney.
# On a paid / advanced account you can switch to Nova 2 Lite, e.g. ANDAAZ_MODEL_ID=global.amazon.nova-2-lite-v1:0
MODEL_ID = os.environ.get("ANDAAZ_MODEL_ID", "amazon.nova-lite-v1:0")
# Hindi speech when Amazon Transcribe is not available (Transcribe needs the Paid plan).
SPEECH_MODEL_ID = os.environ.get("ANDAAZ_SPEECH_MODEL_ID", "mistral.voxtral-small-24b-2507")
# auto = try Amazon Transcribe, fall back to the Bedrock speech model if the plan blocks it
SPEECH_BACKEND = os.environ.get("ANDAAZ_SPEECH", "auto")   # auto | transcribe | bedrock

@lru_cache
def client(name: str):
    # boto3 is imported here, not at module top, so the offline/local path
    # (captions + rules, local_lambda, server) runs without it installed.
    import boto3
    from botocore.config import Config
    cfg = Config(region_name=REGION, retries={"max_attempts": 8, "mode": "adaptive"},
                 read_timeout=300, connect_timeout=10)
    return boto3.client(name, config=cfg)


@lru_cache
def account_id() -> str:
    return client("sts").get_caller_identity()["Account"]


def bucket_name() -> str:
    return os.environ.get("ANDAAZ_BUCKET") or f"andaaz-se-{account_id()}-{REGION}"


def ensure_bucket() -> str:
    """Create the private working bucket once (idempotent)."""
    s3 = client("s3")
    name = bucket_name()
    try:
        s3.head_bucket(Bucket=name)
        return name
    except s3.exceptions.ClientError as e:
        if e.response["Error"]["Code"] not in ("404", "NoSuchBucket", "NotFound"):
            raise
    kwargs = {"Bucket": name}
    if REGION != "us-east-1":
        kwargs["CreateBucketConfiguration"] = {"LocationConstraint": REGION}
    s3.create_bucket(**kwargs)
    s3.put_public_access_block(Bucket=name, PublicAccessBlockConfiguration={
        "BlockPublicAcls": True, "IgnorePublicAcls": True,
        "BlockPublicPolicy": True, "RestrictPublicBuckets": True})
    # uploads are deleted after 7 days to keep cost and privacy in check
    s3.put_bucket_lifecycle_configuration(Bucket=name, LifecycleConfiguration={"Rules": [
        {"ID": "expire-uploads", "Status": "Enabled", "Filter": {"Prefix": "uploads/"},
         "Expiration": {"Days": 7}}]})
    return name


def upload(path: Path, key: str) -> str:
    name = ensure_bucket()
    client("s3").upload_file(str(path), name, key)
    return f"s3://{name}/{key}"
