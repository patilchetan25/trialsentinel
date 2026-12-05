# ADR-0004: Censoring-aware chronological split

**Status:** Accepted (built).

**Context.** A random split leaks the future into training. But a split on the newest trials is
also biased: recent trials with a final status are mostly fast failures; long successful trials are
still running (censoring).

**Decision.** Train on start < 2014, validate on 2014–2015, test on 2016–2018. The years live in
`params.yaml`.

**Consequences.** The test set reflects realistic outcomes. The model never sees post-2018 designs,
so we flag them as `out_of_distribution` in the API and watch drift.
