# ADR-0018: Drift monitoring with our own PSI instead of Evidently

**Status:** Accepted (built).

**Context.** Trial outcomes arrive years later, so model accuracy can't be watched on new trials; the inputs can.
Evidently was planned, but its newest version (0.7.23) fails on import with pandas 3: it uses a private pandas
function that pandas 3 removed.

**Decision.** Compute the Population Stability Index per model feature in `src/monitoring/drift.py`: categories,
flags and small counts get one bucket per value; numbers get ten buckets from the training deciles; missing values
and categories never seen in training get their own buckets. Reference = training trials, current = the newest
trials. Retraining is recommended when at least 30% of features reach PSI ≥ 0.25. It runs as a DVC stage with a
JSON metric and an HTML table.

**Consequences.** No new dependency, about sixty tested lines, and every number can be explained. Costs: no ready-made
visual report and no other statistical tests (KS, chi-square). Downgrading pandas for the whole project was
rejected as a higher cost than writing the check.
