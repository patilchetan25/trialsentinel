# ADR-0003: Leakage policy, start-time features only

**Context.** The API returns each trial as it looks today. Many fields (actual enrollment,
completion dates, results, `whyStopped`) are only known after the trial ends.

**Decision.** Features may only use information known at the start date. Banned columns are listed
in `docs/data.md` and enforced by a pytest leakage test. Planned enrollment is used only when the
enrollment type is ANTICIPATED.

**Consequences.** Lower but honest metrics. Some trials lose the enrollment feature (it is set to
missing when only ACTUAL is available); LightGBM handles missing values natively.
