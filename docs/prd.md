# PRD: TrialSentinel

> PRD = Product Requirements Document: *what* we build and *why*, before *how*.

## Problem
Many phase 2–3 clinical trials are terminated or withdrawn. Each failure wastes money, time and
patient effort. Clinical operations teams want an **early warning at trial start**: which trials
look risky, and why?

## Users
- **Clinical operations / portfolio managers:** review risk across many trials
- **Trial designers:** check a planned design against similar past trials

## Product scope
1. **Risk score:** probability that a trial ends TERMINATED or WITHDRAWN (vs COMPLETED)
2. **Enrollment duration:** predicted months from start to primary completion
3. **Explanation:** top SHAP features for each prediction
4. **Risk report:** an AI agent finds similar past trials on ClinicalTrials.gov (what happened to them and
   why) and writes a report, together with the model's risk, duration and top reasons, where **every claim
   cites a source**
5. **Audit trail:** every prediction and report is logged with the model version and sources

**Decision support only.** A human makes every decision; the tool never acts by itself.

## Out of scope
Patient-level data (no PHI), real-time trial monitoring, regulatory submissions, company branding.

## Success metrics
| Type | Metric | Target |
|---|---|---|
| Model | ROC-AUC on the chronological test set | beats the logistic regression baseline (target ≥ 0.75) |
| Model | PR-AUC | beats baseline (the failure class is the minority) |
| Model | Calibration (Brier score) | lower than baseline |
| Agent | Faithfulness on the golden set | ≥ 0.85 |
| Agent | Citation rate (claims with a valid source) | 100% |
| System | `/predict` p99 latency (warm) | < 200 ms |
| System | Report latency | < 30 s |
| Cost | Monthly AWS bill during development | ≤ $30 |

## Non-functional requirements
- **Trust:** reproducible training (versioned data, fixed seeds, pinned dependencies)
- **Security:** least-privilege IAM, encryption at rest, no long-lived AWS keys
- **Availability:** best effort (portfolio demo, no SLA)

## Risks
| Risk | Mitigation |
|---|---|
| Data leakage makes the model look better than it is | Leakage policy + automated leakage test (see `data.md`) |
| Test set biased toward fast failures (censoring) | Test only on trials that had time to finish (ADR-0004) |
| LLM invents facts | Rule-based citation check + an LLM judge that checks each claim against its cited sources (ADR-0015) |
| AWS bill surprise | Budgets alarms, no always-on resources (ADR-0002) |
