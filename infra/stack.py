"""Andaaz Se infrastructure: everything here is on the AWS Free plan list.

API Gateway (HTTP API, throttled) -> Lambda (andaaz.handlers.api, X-Ray) -> DynamoDB (recipes)
S3 bucket for uploaded clips (private, encrypted, TLS-only, 7-day expiry),
CloudWatch alarms -> SNS e-mail, a CloudWatch dashboard, and a $5 monthly budget alert.
"""
from __future__ import annotations

from pathlib import Path

from aws_cdk import (
    CfnOutput,
    Duration,
    RemovalPolicy,
    Stack,
)
from aws_cdk import aws_apigatewayv2 as apigw
from aws_cdk import aws_apigatewayv2_integrations as integrations
from aws_cdk import aws_budgets as budgets
from aws_cdk import aws_cloudwatch as cw
from aws_cdk import aws_cloudwatch_actions as cw_actions
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_logs as logs
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_sns as sns
from aws_cdk import aws_sns_subscriptions as subs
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
        # Least privilege: the API only reads/writes recipe items. No Scan on other tables,
        # no delete, no S3 or Rekognition (those belong to the video worker).
        fn.add_to_role_policy(iam.PolicyStatement(
            actions=["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:Scan"],
            resources=[table.table_arn],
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

        # ---- operations: alarms -> SNS e-mail, and a dashboard -------------------------
        email = self.node.try_get_context("alertEmail")
        topic = sns.Topic(self, "Alerts", display_name="Andaaz Se alerts", enforce_ssl=True)
        if email:
            topic.add_subscription(subs.EmailSubscription(email))
        five = Duration.minutes(5)
        alarms = [
            cw.Alarm(self, "LambdaErrors", metric=fn.metric_errors(period=five, statistic="Sum"),
                     threshold=1, evaluation_periods=1,
                     alarm_description="The API Lambda raised an error (see logs, filter level=ERROR)"),
            cw.Alarm(self, "LambdaThrottles", metric=fn.metric_throttles(period=five, statistic="Sum"),
                     threshold=1, evaluation_periods=1, alarm_description="Lambda is being throttled"),
            cw.Alarm(self, "SlowRequests", metric=fn.metric_duration(period=five, statistic="p95"),
                     threshold=20_000, evaluation_periods=2,
                     alarm_description="p95 latency above 20 s (API Gateway cuts off at 30 s)"),
            cw.Alarm(self, "Api5xx", metric=api.metric_server_error(period=five, statistic="Sum"),
                     threshold=3, evaluation_periods=1, alarm_description="API returned 5xx responses"),
        ]
        for a in alarms:
            a.add_alarm_action(cw_actions.SnsAction(topic))
            a.apply_removal_policy(RemovalPolicy.DESTROY)

        dash = cw.Dashboard(self, "Dashboard", dashboard_name="AndaazSe")
        dash.add_widgets(
            cw.GraphWidget(title="Requests and errors", left=[
                api.metric_count(period=five, statistic="Sum"),
                api.metric_client_error(period=five, statistic="Sum"),
                api.metric_server_error(period=five, statistic="Sum")]),
            cw.GraphWidget(title="Lambda latency (ms)", left=[
                fn.metric_duration(period=five, statistic="p50"),
                fn.metric_duration(period=five, statistic="p95")]),
            cw.AlarmStatusWidget(title="Alarms", alarms=alarms),
        )
        dash.add_widgets(cw.LogQueryWidget(
            title="Recipes created (structured logs)", log_group_names=[fn.log_group.log_group_name], width=24,
            query_lines=["fields @timestamp, path, status, ms, recipe, ingredients",
                         "filter event = 'request'", "sort @timestamp desc", "limit 20"]))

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
        CfnOutput(self, "DashboardUrl", value=f"https://console.aws.amazon.com/cloudwatch/home?region={self.region}#dashboards:name=AndaazSe")
        CfnOutput(self, "TableName", value=table.table_name)
        CfnOutput(self, "BucketName", value=bucket.bucket_name)
