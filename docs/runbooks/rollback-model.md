# Runbook: Roll back the model

**When:** a newly promoted model behaves badly (prediction distribution jumps, many complaints,
error rate up after a promotion).

1. Find the current and previous versions:
   `aws sagemaker list-model-packages --model-package-group-name trialsentinel-risk --sort-order Descending`
2. Reject the bad version:
   `aws sagemaker update-model-package --model-package-arn <bad_arn> --model-approval-status Rejected`
3. Approve the previous good version again:
   `aws sagemaker update-model-package --model-package-arn <good_arn> --model-approval-status Approved`
4. The approval event triggers `promote_fn`, which updates `/trialsentinel/champion/model_uri` in SSM.
   Check: `aws ssm get-parameter --name /trialsentinel/champion/model_uri`
5. Force new Lambda containers to load it: publish a new version / update an env var
   (`MODEL_REFRESH=<timestamp>`) on `api_fn`.
6. Verify: `GET /health` shows the old version; `POST /predict` returns `model_version` = good version.
   Cache keys include the version, so no stale scores are served.
7. Write a short postmortem in `docs/postmortems/`.
