"""Small AWS helpers: config, clients, S3 bucket."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import boto3
from botocore.config import Config

REGION = os.environ.get("AWS_REGION", os.environ.get("AWS_DEFAULT_REGION", "us-east-1"))
# Nova 2 Lite has no in-Region endpoint in us-east-1, so use the US geo inference profile.
MODEL_ID = os.environ.get("ANDAAZ_MODEL_ID", "us.amazon.nova-2-lite-v1:0")

_cfg = Config(region_name=REGION, retries={"max_attempts": 8, "mode": "adaptive"},
              read_timeout=300, connect_timeout=10)


@lru_cache
def client(name: str):
    return boto3.client(name, config=_cfg)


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
