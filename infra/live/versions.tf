# The main Terraform project: everything except the state bucket (see ../bootstrap).
# Credentials come from the environment: locally `export AWS_PROFILE=trialsentinel`; in CI, OIDC.

terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  backend "s3" {
    bucket       = "trialsentinel-tfstate-088303893170" # created by ../bootstrap
    key          = "live/terraform.tfstate"             # the path of this project's state file
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true # a lock file in S3 stops two runs from changing things at once
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { project = "trialsentinel", managed_by = "terraform" }
  }
}

data "aws_caller_identity" "current" {}
