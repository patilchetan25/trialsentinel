# Bootstrap: creates ONLY the S3 bucket that stores the state of all other Terraform code.
# Its own (tiny) state stays local, because the bucket can't store the state of its own creation.

terraform {
  required_version = ">= 1.10" # 1.10+ can lock state with a file in S3
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0" # any 6.x version, never 7 (breaking changes)
    }
  }
}

provider "aws" {
  region  = "us-east-1"
  profile = "trialsentinel" # the CLI profile of the deploy user
  default_tags {            # every resource gets these tags automatically
    tags = { project = "trialsentinel", managed_by = "terraform" }
  }
}

data "aws_caller_identity" "current" {} # reads the account ID (for a globally unique name)

resource "aws_s3_bucket" "tfstate" {
  bucket = "trialsentinel-tfstate-${data.aws_caller_identity.current.account_id}"
  lifecycle { prevent_destroy = true } # Terraform refuses to delete this bucket
}

resource "aws_s3_bucket_versioning" "tfstate" {
  bucket = aws_s3_bucket.tfstate.id
  versioning_configuration { status = "Enabled" } # every old state stays recoverable
}

resource "aws_s3_bucket_server_side_encryption_configuration" "tfstate" {
  bucket = aws_s3_bucket.tfstate.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" } # encrypted at rest
  }
}

resource "aws_s3_bucket_public_access_block" "tfstate" {
  bucket                  = aws_s3_bucket.tfstate.id
  block_public_acls       = true # the state can contain sensitive values:
  block_public_policy     = true # it must never become public
  ignore_public_acls      = true
  restrict_public_buckets = true
}

output "state_bucket" {
  value = aws_s3_bucket.tfstate.bucket # printed after apply; the main config needs this name
}
