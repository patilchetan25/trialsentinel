# TrialSentinel Docs

| Doc | What it answers |
|---|---|
| [prd.md](prd.md) | What problem do we solve, for whom, and how do we measure success? |
| [data.md](data.md) | Where does the data come from, what is the label, and how do we avoid leakage? |
| [aws-architecture.md](aws-architecture.md) | Which AWS services do we use, why, what does it cost, and how is it secured? |
| [design/HLD.md](design/HLD.md) | High-level design: components, data flows, trade-offs, failures, scaling |
| [design/LLD.md](design/LLD.md) | Low-level design: modules, Lambda functions, API contracts, DynamoDB schema, sequences |
| [mlops.md](mlops.md) | How models are tracked, tested, gated, deployed, monitored and retrained |
| [model_card.md](model_card.md) | The model's purpose, data, metrics and limits (filled in Block 2) |
| [adr/](adr/README.md) | Architecture Decision Records: one file per important decision |
| [runbooks/](runbooks/) | What to do when something breaks |

**New word: ADR (Architecture Decision Record)** = a short note: the decision, why we made it,
and what it costs us. Interviewers love ADRs because they show you think about trade-offs.
