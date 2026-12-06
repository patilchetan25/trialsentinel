output "alerts_topic_arn" {
  description = "SNS topic for all alarms (later: CloudWatch alarms publish here too)"
  value       = aws_sns_topic.alerts.arn
}
