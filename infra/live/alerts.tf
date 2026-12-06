# One place for every warning: budgets now, CloudWatch alarms later, all to one email.

resource "aws_sns_topic" "alerts" {
  name = "trialsentinel-alerts"
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email # AWS sends a confirmation email: the link must be clicked once
}

# Who may publish to the topic: AWS Budgets, and only on behalf of this account
data "aws_iam_policy_document" "alerts" {
  statement {
    sid       = "AllowBudgetsFromThisAccount"
    actions   = ["SNS:Publish"]
    resources = [aws_sns_topic.alerts.arn]
    principals {
      type        = "Service"
      identifiers = ["budgets.amazonaws.com"]
    }
    condition { # protects against another account's budget using our topic ("confused deputy")
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }
  }
}

resource "aws_sns_topic_policy" "alerts" {
  arn    = aws_sns_topic.alerts.arn
  policy = data.aws_iam_policy_document.alerts.json
}
