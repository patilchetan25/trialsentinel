"""Report jobs for the async flow: a DynamoDB job table, an SQS queue, and an S3 audit log.

All three are configured by environment variables on AWS; locally they are absent and the
synchronous /report endpoint of the agent service is used instead.
"""

import json
import os
import uuid
from datetime import UTC, datetime

JOB_TTL_DAYS = (
    7  # DynamoDB deletes finished jobs after a week (TTL attribute "expires_at")
)


def new_job(request: dict) -> dict:
    """A queued job; the request and later the result are stored as JSON text (simple, no Decimal issues)."""
    now = datetime.now(UTC)
    return {
        "job_id": str(uuid.uuid4()),
        "status": "queued",
        "created_at": now.isoformat(),
        "request_json": json.dumps(request),
        "expires_at": int(now.timestamp()) + JOB_TTL_DAYS * 86400,
    }


def public_view(job: dict) -> dict:
    """What GET /reports/{id} returns: status and result, never the stored request."""
    view = {
        "job_id": job["job_id"],
        "status": job["status"],
        "created_at": job["created_at"],
    }
    if "attempts" in job:
        view["attempts"] = int(job["attempts"])  # DynamoDB returns numbers as Decimal
    if "error" in job:
        view["error"] = job["error"]
    if "result_json" in job:
        view["result"] = json.loads(job["result_json"])
    return view


class DynamoJobStore:
    def __init__(self, table):
        self.table = table  # a boto3 DynamoDB Table

    def put(self, job: dict) -> None:
        self.table.put_item(Item=job)

    def get(self, job_id: str) -> dict | None:
        return self.table.get_item(Key={"job_id": job_id}).get("Item")

    def update(self, job_id: str, **fields) -> None:
        self.table.update_item(
            Key={"job_id": job_id},
            UpdateExpression="SET " + ", ".join(f"#{k} = :{k}" for k in fields),
            ExpressionAttributeNames={
                f"#{k}": k for k in fields
            },  # "status" is a reserved word
            ExpressionAttributeValues={f":{k}": v for k, v in fields.items()},
        )

    def count_today(self, day: str, cap: int, expires_at: int) -> bool:
        """Add one to today's report counter, atomically; False (and no change) if the cap is reached."""
        try:
            self.table.update_item(
                Key={
                    "job_id": f"counter#{day}"
                },  # same table, a key no job ID can have
                UpdateExpression="ADD #n :one SET expires_at = :exp",
                ConditionExpression="attribute_not_exists(#n) OR #n < :cap",
                ExpressionAttributeNames={"#n": "count"},
                ExpressionAttributeValues={":one": 1, ":cap": cap, ":exp": expires_at},
            )
        except self.table.meta.client.exceptions.ConditionalCheckFailedException:
            return False
        return True


class SqsQueue:
    def __init__(self, client, url: str):
        self.client, self.url = client, url

    def send(self, job_id: str) -> None:
        self.client.send_message(
            QueueUrl=self.url, MessageBody=json.dumps({"job_id": job_id})
        )


class S3AuditWriter:
    """One JSON object per report: s3://bucket/<prefix>/YYYY/MM/DD/<request_id>.json (versioned bucket)."""

    def __init__(self, s3, uri: str):
        self.s3 = s3
        self.bucket, _, prefix = uri.removeprefix("s3://").partition("/")
        self.prefix = prefix.strip("/")

    def __call__(self, record: dict) -> None:
        day = record["timestamp"][:10].replace("-", "/")
        key = f"{self.prefix}/{day}/{record['request_id']}.json"
        self.s3.put_object(
            Bucket=self.bucket, Key=key, Body=json.dumps(record, default=str)
        )


def from_env() -> tuple:
    """(job store, queue) from REPORT_TABLE and REPORT_QUEUE_URL; (None, None) when not configured."""
    table, url = os.getenv("REPORT_TABLE"), os.getenv("REPORT_QUEUE_URL")
    if not table:
        return None, None
    import boto3  # only on AWS

    store = DynamoJobStore(boto3.resource("dynamodb").Table(table))
    return store, SqsQueue(boto3.client("sqs"), url) if url else None
