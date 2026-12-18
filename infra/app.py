#!/usr/bin/env python3
"""CDK app for Andaaz Se.

    python infra/build_lambda.py          # once, from the repo root
    cd infra && cdk synth                 # no AWS account needed
    cdk deploy                            # after `aws login`
    bash scripts/deploy.sh                # or all of it in one go (AWS CloudShell)
    cdk deploy -c alertEmail=you@example.com   # optional budget alert e-mail
"""
import os

import aws_cdk as cdk
from stack import AndaazStack

app = cdk.App()
# us-east-1 by default (our main account); override with AWS_REGION / CDK_DEFAULT_REGION
region = os.environ.get("CDK_DEFAULT_REGION") or os.environ.get("AWS_REGION") or "us-east-1"
AndaazStack(app, "AndaazSe", description="Andaaz Se: Hindi cooking video to measured recipe",
            env=cdk.Environment(account=os.environ.get("CDK_DEFAULT_ACCOUNT"), region=region))
app.synth()
