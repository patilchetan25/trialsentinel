output "alerts_topic_arn" {
  description = "SNS topic for all alarms (later: CloudWatch alarms publish here too)"
  value       = aws_sns_topic.alerts.arn
}

output "artifacts_bucket" {
  description = "DVC remote and artifact storage"
  value       = aws_s3_bucket.artifacts.bucket
}

output "api_url" {
  description = "Public API endpoint (needs the x-api-token header, except /health)"
  value       = aws_apigatewayv2_api.http.api_endpoint
}

output "ecr_repositories" {
  value = { for name, repo in aws_ecr_repository.images : name => repo.repository_url }
}
