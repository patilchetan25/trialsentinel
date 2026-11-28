# Runbook: Data pipeline failure

**When:** the Step Functions execution fails, or the SNS alert email arrives.

1. Open the Step Functions console → the failed execution → see which state is red.
2. Open that Lambda's CloudWatch logs (link from the state). Read the **last** error line first.
3. Common causes:
   | Symptom | Cause | Fix |
   |---|---|---|
   | HTTP 429 / 5xx from ClinicalTrials.gov | API rate limit / outage | Wait, then re-run the execution |
   | `SchemaError` from pandera | The API changed a field | Inspect `quarantine/`, update schema + flatten code, add a test |
   | > 5% rows quarantined | Data quality drop | Do not retrain; investigate the bad rows |
   | Lambda timeout | Too many pages for one call | Lower `max_pages` per call / split with Map state |
   | `AccessDenied` | IAM role missing a permission | Add the grant in CDK, redeploy |
4. Re-run: Step Functions → "New execution" with the same input. Raw writes are per `ingest_date`,
   so a re-run overwrites only that day's partition (idempotent).
5. Do not start training until the pipeline is green.
