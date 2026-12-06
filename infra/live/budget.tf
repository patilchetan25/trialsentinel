# A budget is an alarm, not a limit: AWS emails us, it does not stop resources.

resource "aws_budgets_budget" "project" {
  name         = "trialsentinel-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  cost_filter { # only this project's resources (needs the "project" cost allocation tag activated)
    name   = "TagKeyValue"
    values = ["user:project$trialsentinel"]
  }

  notification { # warn when 80% of the limit is actually spent
    comparison_operator       = "GREATER_THAN"
    threshold                 = 80
    threshold_type            = "PERCENTAGE"
    notification_type         = "ACTUAL"
    subscriber_sns_topic_arns = [aws_sns_topic.alerts.arn]
  }

  notification { # warn early when AWS forecasts the month will end above the limit
    comparison_operator       = "GREATER_THAN"
    threshold                 = 100
    threshold_type            = "PERCENTAGE"
    notification_type         = "FORECASTED"
    subscriber_sns_topic_arns = [aws_sns_topic.alerts.arn]
  }

  depends_on = [aws_sns_topic_policy.alerts] # Budgets must be allowed to publish first
}
