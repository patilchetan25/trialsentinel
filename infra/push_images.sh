#!/usr/bin/env bash
# Build both images for Lambda and push them to ECR, tagged with the current git commit.
#   AWS_PROFILE=trialsentinel infra/push_images.sh
set -euo pipefail
cd "$(dirname "$0")/.."

git diff --quiet HEAD || { echo "Commit your changes first: the image tag must name a commit."; exit 1; }
TAG=$(git rev-parse --short=12 HEAD)
REGION=us-east-1
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
REGISTRY="$ACCOUNT.dkr.ecr.$REGION.amazonaws.com"

aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "$REGISTRY"
for name in api worker; do
  # --provenance=false --sbom=false: Lambda accepts single images only, not image indexes with attestations
  docker buildx build --platform linux/amd64 --provenance=false --sbom=false \
    -f "docker/$name.Dockerfile" -t "$REGISTRY/trialsentinel-$name:$TAG" --push .
done
echo "Pushed tag $TAG. Next: set image_tag = \"$TAG\" in infra/live/terraform.tfvars and run terraform apply."
