#!/usr/bin/env python3
"""CDK app for Andaaz Se.

    python infra/build_lambda.py          # once, from the repo root
    cd infra && cdk synth                 # no AWS account needed
    cdk deploy                            # after `aws login`
    cdk deploy -c alertEmail=you@example.com   # optional budget alert e-mail
"""
import aws_cdk as cdk

from stack import AndaazStack

app = cdk.App()
AndaazStack(app, "AndaazSe", description="Andaaz Se: Hindi cooking video to measured recipe")
app.synth()
