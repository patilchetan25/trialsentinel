"""Secrets on AWS: read from SSM Parameter Store at startup, never stored in images, code or Terraform.

SSM_SECRETS="GOOGLE_API_KEY=/trialsentinel/google_api_key,API_TOKEN=/trialsentinel/api_token"
"""

import os


def load_ssm_secrets(ssm=None) -> list[str]:
    """Set each listed environment variable from its SSM parameter (encrypted), unless already set."""
    pairs = [
        item.split("=", 1)
        for item in os.getenv("SSM_SECRETS", "").split(",")
        if "=" in item
    ]
    missing = [
        (name.strip(), path.strip())
        for name, path in pairs
        if not os.getenv(name.strip())
    ]
    if not missing:
        return []
    if ssm is None:
        import boto3  # only on AWS

        ssm = boto3.client("ssm")
    for name, path in missing:
        os.environ[name] = ssm.get_parameter(Name=path, WithDecryption=True)[
            "Parameter"
        ]["Value"]
    return [name for name, _ in missing]


def auth_headers() -> dict:
    """The token header for calls to the risk API (empty locally, where no token is set)."""
    token = os.getenv("API_TOKEN")
    return {"x-api-token": token} if token else {}
