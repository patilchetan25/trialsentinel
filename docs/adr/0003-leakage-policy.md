# ADR-0003: Leakage policy, start-time features only

**Status:** Accepted (built).

**Context.** The API returns each trial as it looks today. Many fields (actual enrollment,
completion dates, results, `whyStopped`) are only known after the trial ends.

**Decision.** Features may only use information known at the start date. Banned columns are listed
in `docs/data.md` and enforced by a pytest leakage test. Planned enrollment is used only when the
enrollment type is ESTIMATED (the API v2 value for a planned count).

**Consequences.** Lower but honest metrics. In a 1,000-trial sample, 89% of finished trials report
ACTUAL enrollment, only 3.5% ESTIMATED, and 7.4% have no type. So the enrollment count is almost never
available leak-free; we will likely drop it as a feature (decision in Block 2, after checking the full data).
