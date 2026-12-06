# Runbook: Deploy the serving stack

**When:** first deployment, or after changing the serving code or publishing a new model.
All commands run from the repository root with `export AWS_PROFILE=trialsentinel`, on an up-to-date `main`.

**Once per account: the two secrets** (created by hand so they never appear in code or Terraform state):
```bash
aws ssm put-parameter --name /trialsentinel/google_api_key --type SecureString \
  --value "$(grep '^GOOGLE_API_KEY=' .env | cut -d= -f2-)"
aws ssm put-parameter --name /trialsentinel/api_token --type SecureString --value "$(openssl rand -hex 32)"
```

**1. Infrastructure without Lambdas** (first time only): `cd infra/live && terraform plan && terraform apply`.

**2. Publish the model and the worker's data:** `python -m src.serving.publish` prints `MODEL_S3_URI` and
`AGENT_DATA_S3_URI`. It refuses to run with uncommitted changes.

**3. Push the images:** `infra/push_images.sh` prints the tag (the current commit).

**4. Point Terraform at them:** in `infra/live/terraform.tfvars` set `image_tag`, `model_s3_uri` and
`agent_data_s3_uri`, then `terraform plan` (read "to destroy") and `terraform apply`.

**5. Smoke test:**
```bash
API=$(terraform -chdir=infra/live output -raw api_url)
TOKEN=$(aws ssm get-parameter --name /trialsentinel/api_token --with-decryption --query Parameter.Value --output text)
curl -s "$API/health"                                   # open: status, model version, lineage
curl -s -o /dev/null -w "%{http_code}\n" "$API/options"   # 401 without the token
curl -s -H "x-api-token: $TOKEN" "$API/options"         # 200 with it
```

**Rollback:** set `model_s3_uri` (and `image_tag`) back to the previous values and `terraform apply`. Old model
folders and images are never overwritten.
