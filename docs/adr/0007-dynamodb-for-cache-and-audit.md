# ADR-0007: DynamoDB for cache and audit log

**Status:** Partly superseded by ADR-0021: DynamoDB holds the report jobs; the audit log is written to S3; no cache yet.

**Context.** The old plan used Redis (cache) and Postgres (audit). On AWS, ElastiCache and RDS need
a VPC, and Lambda in a VPC needs a NAT Gateway to call public APIs: an always-on cost.

**Decision.** DynamoDB on-demand: table `ts-cache` with TTL, table `ts-audit` with single-table design
and two GSIs. Daily export to S3 for SQL analysis with Athena.

**Consequences.** Serverless and cheap. Costs: no SQL joins (we design access patterns up front),
and the cache is ~5–10 ms instead of sub-millisecond, which is fine for our latency budget.
