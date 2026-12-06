output "alerts_topic_arn" {
  description = "SNS topic for all alarms (later: CloudWatch alarms publish here too)"
  value       = aws_sns_topic.alerts.arn
}

output "artifacts_bucket" {
  description = "DVC remote and artifact storage"
  value       = aws_s3_bucket.artifacts.bucket
}
