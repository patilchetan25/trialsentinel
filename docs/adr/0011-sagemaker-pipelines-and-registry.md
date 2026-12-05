# ADR-0011: SageMaker Pipelines + Model Registry for the gate

**Status:** Superseded by ADR-0019 (DVC pipelines + MLflow registry gate).

**Context.** Promotion must be automatic and only happen when a model beats the baseline and the
current champion.

**Decision.** A SageMaker Pipeline runs features → training jobs → evaluation → ConditionStep →
RegisterModel. "Champion" = the latest Approved package in group `trialsentinel-risk`. An EventBridge
rule on approval calls `promote_fn`, which writes the model URI to SSM. Runs are tracked in
SageMaker serverless MLflow.

**Consequences.** The gate is enforced by the pipeline, not by memory. Rollback = approve the previous
package again. Cost: SageMaker SDK learning curve; local runs use the same code through plain Python.
