# ADR-0020: Terraform for infrastructure as code

**Status:** Accepted (built: remote state, alert topic, project budget). Supersedes ADR-0010.

**Context.** ADR-0010 chose AWS CDK in Python, mainly to keep one language. Terraform is the more common tool
in job descriptions and works across clouds, and its explicit `plan` step shows every change before it happens.

**Decision.** Define all AWS resources with Terraform (HCL) in `infra/`:
1. `infra/bootstrap/` creates only the state bucket (versioned, encrypted, public access blocked,
   `prevent_destroy`). Its own tiny state stays local, because a bucket can't hold the state of its own creation.
2. `infra/live/` holds everything else, with its state in that bucket (`backend "s3"`, `use_lockfile = true`, so
   two runs can't change the same resources at once).
3. Every resource is tagged `project=trialsentinel` through `default_tags`; the project budget filters on that tag.
4. Secrets never enter Terraform code, variables or state: they are created once in SSM Parameter Store and only
   referenced. Personal values (the alert email) live in a git-ignored `terraform.tfvars`; a public
   `terraform.tfvars.example` shows the shape.
5. Credentials come from the environment: a dedicated deploy IAM user locally (`AWS_PROFILE`), GitHub OIDC in CI.
6. Every change is `terraform plan` first, read ("how many to destroy?"), then `apply`.

**Consequences.** Reproducible, reviewable infrastructure; `terraform destroy` removes everything. Costs: a
second language (HCL), and the state is ours to protect (hence versioning, encryption and locking). Unlike
CloudFormation, a failed apply doesn't roll back automatically; it stops, and the next plan shows what is left.
