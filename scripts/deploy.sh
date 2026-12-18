#!/usr/bin/env bash
# One-command deploy of Andaaz Se to AWS. Made for AWS CloudShell (no keys, nothing to download on your laptop).
#
#   git clone https://github.com/ImranFarhat01/andaaz-se && cd andaaz-se
#   bash scripts/deploy.sh                      # deploy to us-east-1
#   bash scripts/deploy.sh you@example.com      # also e-mail alarms and a $5 budget alert
#   bash scripts/deploy.sh --destroy            # delete everything it created
#
# Everything it creates is on the AWS Free plan list: Lambda, API Gateway, DynamoDB (on demand),
# S3, CloudWatch, SNS, Budgets. Nothing here upgrades your account or starts a paid plan.
set -euo pipefail
cd "$(dirname "$0")/.."

export AWS_REGION="${AWS_REGION:-us-east-1}" CDK_DEFAULT_REGION="${AWS_REGION:-us-east-1}"
step() { printf '\n\033[1;33m==> %s\033[0m\n' "$*"; }

step "Checking AWS sign-in"
ACCOUNT=$(aws sts get-caller-identity --query Account --output text) || {
  echo "Not signed in. In CloudShell this works automatically; elsewhere run: aws login"; exit 1; }
export CDK_DEFAULT_ACCOUNT="$ACCOUNT"
echo "account $ACCOUNT, region $AWS_REGION"

step "Finding Python 3.10+ (CDK needs it; CloudShell's default python3 is 3.9)"
PY=""
for p in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$p" >/dev/null && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then PY="$p"; break; fi
done
if [ -z "$PY" ]; then
  echo "Installing python3.12 (free, from Amazon Linux packages)"
  sudo dnf install -y -q python3.12 python3.12-pip >/dev/null && PY=python3.12
fi
echo "using $($PY --version)"

step "Installing CDK libraries into .venv-deploy"
[ -d .venv-deploy ] || "$PY" -m venv .venv-deploy
.venv-deploy/bin/pip install -q --upgrade pip
.venv-deploy/bin/pip install -q -r infra/requirements.txt
export PATH="$PWD/.venv-deploy/bin:$PATH"
CDK=(npx --yes aws-cdk@latest)

cd infra
if [ "${1:-}" = "--destroy" ]; then
  step "Deleting the AndaazSe stack"
  [ -d build/api ] || python build_lambda.py
  "${CDK[@]}" destroy AndaazSe --force
  exit 0
fi

step "Building the Lambda package (no Docker)"
python build_lambda.py

step "Bootstrapping CDK in $AWS_REGION (first time only, safe to repeat)"
"${CDK[@]}" bootstrap "aws://$ACCOUNT/$AWS_REGION"

step "Deploying"
CTX=()
[ -n "${1:-}" ] && CTX=(-c "alertEmail=$1")
"${CDK[@]}" deploy AndaazSe --require-approval never "${CTX[@]}" --outputs-file ../cdk-outputs.json

URL=$(python -c "import json; print(json.load(open('../cdk-outputs.json'))['AndaazSe']['Url'])")
step "Smoke test"
curl -fsS --retry 3 --retry-all-errors "$URL/api/health" && echo \
  || echo "The API didn't answer yet. Give it a minute, then open the link below."
printf '\n\033[1;32mLive at: %s\033[0m\n' "$URL"
[ -n "${1:-}" ] && echo "Check $1 and click 'Confirm subscription' in the AWS Notifications e-mail."
