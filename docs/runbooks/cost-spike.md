# Runbook: Cost spike

**When:** an AWS Budgets alarm email arrives.

1. Open Cost Explorer → group by **Service** → last 7 days, daily.
2. Check the usual suspects first:
   - SageMaker: a training job stuck, a notebook or an endpoint left running
   - Bedrock: a loop calling Claude (check the report worker's invocation count)
   - ECS: the Streamlit service left running
   - NAT Gateway / ALB: should not exist at all
3. Stop the resource. For ECS: scale the service to 0. For SageMaker: `aws sagemaker list-endpoints`
   should return nothing.
4. If you are unsure what created it: everything should be tagged `project=trialsentinel`;
   `cdk destroy` removes the whole stack.
5. Write down what happened and add a guard (alarm, lower concurrency, a max-retry limit).
