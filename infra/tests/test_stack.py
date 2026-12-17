"""CDK assertions: run with `pytest infra/tests` after `python infra/build_lambda.py`."""
import sys
from pathlib import Path

import aws_cdk as cdk
from aws_cdk.assertions import Match, Template

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from stack import AndaazStack  # noqa: E402


def template(**ctx) -> Template:
    app = cdk.App(context=ctx)
    return Template.from_stack(AndaazStack(app, "Test"))


def test_core_resources():
    t = template()
    t.resource_count_is("AWS::DynamoDB::Table", 1)
    t.has_resource_properties("AWS::DynamoDB::Table", {"BillingMode": "PAY_PER_REQUEST"})
    t.has_resource_properties("AWS::Lambda::Function", {
        "Handler": "andaaz.handlers.api", "Runtime": "python3.12", "TracingConfig": {"Mode": "Active"}})
    t.resource_count_is("AWS::CloudWatch::Alarm", 4)
    t.resource_count_is("AWS::CloudWatch::Dashboard", 1)
    t.resource_count_is("AWS::Budgets::Budget", 0)


def test_bucket_is_private_and_encrypted():
    template().has_resource_properties("AWS::S3::Bucket", {
        "PublicAccessBlockConfiguration": {"BlockPublicAcls": True, "BlockPublicPolicy": True,
                                           "IgnorePublicAcls": True, "RestrictPublicBuckets": True},
        "BucketEncryption": Match.any_value()})


def test_api_is_throttled():
    template().has_resource_properties("AWS::ApiGatewayV2::Stage", {
        "DefaultRouteSettings": {"ThrottlingBurstLimit": 10, "ThrottlingRateLimit": 5}})


def test_api_lambda_has_least_privilege():
    policies = template().find_resources("AWS::IAM::Policy")
    actions = set()
    for p in policies.values():
        for st in p["Properties"]["PolicyDocument"]["Statement"]:
            a = st["Action"]
            actions.update(a if isinstance(a, list) else [a])
            assert st.get("Resource") != "*" or set(a if isinstance(a, list) else [a]) <= {
                "xray:PutTraceSegments", "xray:PutTelemetryRecords"}
    assert not any(a.endswith("*") for a in actions), actions
    assert "dynamodb:DeleteItem" not in actions


def test_budget_and_email_when_asked():
    t = template(alertEmail="me@example.com")
    t.resource_count_is("AWS::Budgets::Budget", 1)
    t.resource_count_is("AWS::SNS::Subscription", 1)
