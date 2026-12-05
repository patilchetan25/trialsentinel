# ADR-0005: Accept and document residual leakage

**Status:** Accepted (built).

**Context.** Fields like sites and conditions can be edited after the start date. API v2 does not
provide historical snapshots of a record.

**Decision.** Keep these fields (they are valuable) and document the risk in the model card.
Roadmap: compare the first registered version from the trial history page for a sample, to measure
how much the fields change.

**Consequences.** Metrics may be slightly optimistic. We say so openly; that honesty is part of the design.
