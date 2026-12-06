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

variable "image_tag" {
  description = "Image tag (= git commit) to deploy; empty until images are pushed, so no Lambda is created yet"
  type        = string
  default     = ""
}

variable "model_s3_uri" {
  description = "Published serving folder (python -m src.serving.publish)"
  type        = string
  default     = ""
}

variable "agent_data_s3_uri" {
  description = "Published worker data folder (python -m src.serving.publish)"
  type        = string
  default     = ""
}

variable "google_api_key_parameter" {
  description = "SSM SecureString with the Gemini key (created by hand, never by Terraform)"
  type        = string
  default     = "/trialsentinel/google_api_key"
}

variable "api_token_parameter" {
  description = "SSM SecureString with the API token (created by hand, never by Terraform)"
  type        = string
  default     = "/trialsentinel/api_token"
}

variable "worker_memory_mb" {
  description = "Worker Lambda memory; Lambda gives CPU in proportion to memory (about 1 vCPU per 1.8 GB)"
  type        = number
  default     = 3008 # lowest cost; raise it (e.g. 6144) for ~2x CPU if reports must be faster
}

variable "daily_report_cap" {
  description = "Most reports per day across all users (protects the free LLM quota on the public demo)"
  type        = number
  default     = 20
}
