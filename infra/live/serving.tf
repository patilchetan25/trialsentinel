# The two Lambdas (created once image_tag is set), their logs, and the public HTTP API.

locals {
  deploy = var.image_tag != "" # no Lambda before the images exist in ECR
}

resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/lambda/trialsentinel-api"
  retention_in_days = 14 # logs are deleted after two weeks (cost)
}

resource "aws_cloudwatch_log_group" "worker" {
  name              = "/aws/lambda/trialsentinel-worker"
  retention_in_days = 14
}

resource "aws_cloudwatch_log_group" "http_api" {
  name              = "/aws/apigateway/trialsentinel"
  retention_in_days = 14
}

resource "aws_lambda_function" "api" {
  count         = local.deploy ? 1 : 0
  function_name = "trialsentinel-api"
  role          = aws_iam_role.api.arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.images["api"].repository_url}:${var.image_tag}"
  architectures = ["x86_64"]
  memory_size   = 1024
  timeout       = 30 # API Gateway stops at 29 s anyway
  environment {
    variables = {
      MODEL_S3_URI     = var.model_s3_uri
      REPORT_TABLE     = aws_dynamodb_table.report_jobs.name
      REPORT_QUEUE_URL = aws_sqs_queue.reports.url
      DAILY_REPORT_CAP = tostring(var.daily_report_cap)
      SSM_SECRETS      = "API_TOKEN=${var.api_token_parameter}"
    }
  }
  depends_on = [aws_cloudwatch_log_group.api, aws_iam_role_policy.api]
}

resource "aws_lambda_function" "worker" {
  count         = local.deploy ? 1 : 0
  function_name = "trialsentinel-worker"
  role          = aws_iam_role.worker.arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.images["worker"].repository_url}:${var.image_tag}"
  architectures = ["x86_64"]
  memory_size   = var.worker_memory_mb # more memory = more CPU for the ONNX models
  timeout       = 300                  # a report takes 30-120 s, plus the cold start
  ephemeral_storage { size = 2048 }    # /tmp: documents and embeddings downloaded at cold start
  environment {
    variables = {
      RISK_API_URL      = aws_apigatewayv2_api.http.api_endpoint
      AGENT_DATA_S3_URI = var.agent_data_s3_uri
      REPORT_TABLE      = aws_dynamodb_table.report_jobs.name
      AUDIT_S3_URI      = "s3://${aws_s3_bucket.artifacts.bucket}/audit/reports/"
      AUDIT_PATH        = "/tmp/agent_reports.jsonl"
      MAX_RECEIVES      = tostring(local.max_receives)
      SSM_SECRETS       = "GOOGLE_API_KEY=${var.google_api_key_parameter},API_TOKEN=${var.api_token_parameter}"
    }
  }
  depends_on = [aws_cloudwatch_log_group.worker, aws_iam_role_policy.worker]
}

resource "aws_lambda_event_source_mapping" "reports" {
  count            = local.deploy ? 1 : 0
  event_source_arn = aws_sqs_queue.reports.arn
  function_name    = aws_lambda_function.worker[0].arn
  batch_size       = 1                       # one report per invocation
  scaling_config { maximum_concurrency = 2 } # at most 2 reports at once: protects cost and LLM quota
}
