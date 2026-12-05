# ADR-0010: AWS CDK in Python for infrastructure

**Status:** Proposed, for deployment (Block 7).

**Context.** Clicking in the console is not reproducible. Infrastructure must be versioned like code.

**Decision.** Define all resources with AWS CDK (Python) in `infra/`. Deploy with `cdk deploy` from
CI. Tag everything `project=trialsentinel`.

**Consequences.** One language for the whole project; `cdk destroy` removes everything when we pause.
Terraform is more common across clouds; the concepts (state, plan/diff, modules) transfer.
