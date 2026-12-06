# TrialSentinel Docs

| Doc | What it answers |
|---|---|
| [prd.md](prd.md) | What problem do we solve, for whom, and how do we measure success? |
| [data.md](data.md) | Where does the data come from, what is the label, and how do we avoid leakage? |
| [design/as-built.md](design/as-built.md) | **Start here:** the system as it runs today (local and on AWS), its results, and what changed from the plan |
| [aws-architecture.md](aws-architecture.md) | Planned (Block 7): which AWS services, why, cost and security |
| [design/HLD.md](design/HLD.md) | Planned (Block 7): high-level AWS design: components, flows, trade-offs, failures, scaling |
| [design/LLD.md](design/LLD.md) | Planned (Block 7): low-level AWS design: Lambda functions, API contracts, DynamoDB schema |
| [mlops.md](mlops.md) | How models are tracked, tested, gated, monitored and retrained (built vs planned) |
| [model_card.md](model_card.md) | The models' purpose, data, metrics and limits |
| [adr/](adr/README.md) | Architecture Decision Records: one file per important decision |
| [runbooks/](runbooks/) | How to deploy ([deploy.md](runbooks/deploy.md)), roll back, and what to do when something breaks |

**New word: ADR (Architecture Decision Record)** = a short note: the decision, why we made it,
and what it costs us.
