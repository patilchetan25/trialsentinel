variable "region" {
  description = "AWS region for every resource"
  type        = string
  default     = "us-east-1"
}

variable "alert_email" {
  description = "Where alarms and budget warnings are sent (set it in terraform.tfvars, which git ignores)"
  type        = string
  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.alert_email))
    error_message = "alert_email must be an email address."
  }
}

variable "monthly_budget_usd" {
  description = "Monthly cost limit for resources tagged project=trialsentinel"
  type        = number
  default     = 5
}
