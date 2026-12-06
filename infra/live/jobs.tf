# Async reports: the job queue (with a dead-letter queue) and the job table.

locals {
  max_receives = 3 # tries per report; the worker reads the same number (MAX_RECEIVES)
}

resource "aws_sqs_queue" "reports_dlq" {
  name                      = "trialsentinel-reports-dlq"
  message_retention_seconds = 1209600 # 14 days to inspect failed jobs
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "reports" {
  name                       = "trialsentinel-reports"
  visibility_timeout_seconds = 1800   # at least 6 x the worker's 300 s timeout (AWS guidance)
  message_retention_seconds  = 345600 # 4 days
  sqs_managed_sse_enabled    = true
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.reports_dlq.arn
    maxReceiveCount     = local.max_receives
  })
}

resource "aws_dynamodb_table" "report_jobs" {
  name         = "trialsentinel-report-jobs"
  billing_mode = "PAY_PER_REQUEST" # pay per request, nothing when idle
  hash_key     = "job_id"
  attribute {
    name = "job_id"
    type = "S"
  }
  ttl { # DynamoDB deletes a job after its expires_at time (7 days)
    attribute_name = "expires_at"
    enabled        = true
  }
}
