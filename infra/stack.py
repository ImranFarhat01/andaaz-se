"""Andaaz Se infrastructure: everything here is on the AWS Free plan list.

API Gateway (HTTP API) -> Lambda (andaaz.handlers.api) -> DynamoDB (recipes)
S3 bucket for uploaded clips (private, 7-day expiry), Rekognition access for the
video engine, CloudWatch logs, and a $5 monthly budget alert.
"""
from __future__ import annotations

from pathlib import Path

from aws_cdk import (
    CfnOutput, Duration, RemovalPolicy, Stack,
    aws_apigatewayv2 as apigw,
    aws_apigatewayv2_integrations as integrations,
    aws_budgets as budgets,
    aws_dynamodb as dynamodb,
    aws_iam as iam,
    aws_lambda as lambda_,
    aws_logs as logs,
    aws_s3 as s3,
)
from constructs import Construct

BUILD = Path(__file__).resolve().parent / "build" / "api"


class AndaazStack(Stack):
    def __init__(self, scope: Construct, cid: str, **kwargs) -> None:
        super().__init__(scope, cid, **kwargs)

        table = dynamodb.Table(
            self, "Recipes",
            partition_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.DESTROY,
        )

        bucket = s3.Bucket(
            self, "Clips",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            lifecycle_rules=[s3.LifecycleRule(prefix="uploads/", expiration=Duration.days(7))],
            removal_policy=RemovalPolicy.DESTROY,
            auto_delete_objects=True,
        )

        if not BUILD.exists():
            raise SystemExit("Run `python infra/build_lambda.py` from the repo root first.")

        fn = lambda_.Function(
            self, "Api",
            runtime=lambda_.Runtime.PYTHON_3_12,
            architecture=lambda_.Architecture.X86_64,
            handler="andaaz.handlers.api",
            code=lambda_.Code.from_asset(str(BUILD)),
            memory_size=512,
            timeout=Duration.seconds(29),
            environment={"ANDAAZ_TABLE": table.table_name, "ANDAAZ_BUCKET": bucket.bucket_name},
            log_group=logs.LogGroup(self, "ApiLogs", retention=logs.RetentionDays.ONE_WEEK,
                                    removal_policy=RemovalPolicy.DESTROY),
            tracing=lambda_.Tracing.ACTIVE,
        )
        table.grant_read_write_data(fn)
        bucket.grant_read_write(fn)
        fn.add_to_role_policy(iam.PolicyStatement(
            actions=["rekognition:StartLabelDetection", "rekognition:GetLabelDetection",
                     "rekognition:StartTextDetection", "rekognition:GetTextDetection"],
            resources=["*"],
        ))

        api = apigw.HttpApi(
            self, "Http",
            cors_preflight=apigw.CorsPreflightOptions(
                allow_origins=["*"],
                allow_methods=[apigw.CorsHttpMethod.GET, apigw.CorsHttpMethod.POST],
                allow_headers=["content-type"],
            ),
            default_integration=integrations.HttpLambdaIntegration("ApiFn", fn),
        )
        stage = api.default_stage.node.default_child
        stage.add_property_override("DefaultRouteSettings",
                                    {"ThrottlingBurstLimit": 10, "ThrottlingRateLimit": 5})

        email = self.node.try_get_context("alertEmail")
        if email:
            budgets.CfnBudget(
                self, "Budget",
                budget=budgets.CfnBudget.BudgetDataProperty(
                    budget_type="COST", time_unit="MONTHLY",
                    budget_limit=budgets.CfnBudget.SpendProperty(amount=5, unit="USD")),
                notifications_with_subscribers=[budgets.CfnBudget.NotificationWithSubscribersProperty(
                    notification=budgets.CfnBudget.NotificationProperty(
                        comparison_operator="GREATER_THAN", notification_type="ACTUAL",
                        threshold=50, threshold_type="PERCENTAGE"),
                    subscribers=[budgets.CfnBudget.SubscriberProperty(
                        subscription_type="EMAIL", address=email)])],
            )

        CfnOutput(self, "Url", value=api.api_endpoint, description="Open this in a browser")
        CfnOutput(self, "TableName", value=table.table_name)
        CfnOutput(self, "BucketName", value=bucket.bucket_name)
