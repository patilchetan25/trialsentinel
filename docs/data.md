# Data

## Sources
| Source | Use | Access |
|---|---|---|
| ClinicalTrials.gov API v2 (`https://clinicaltrials.gov/api/v2/studies`) | Main training data + the only RAG corpus (past trials: title, summary, keywords, drug names, why stopped) | Free, no key |

PubMed and openFDA are out of scope: past trials (and why they stopped) are the most relevant evidence,
and every citation points to a trial record a reviewer can open.

## Population
Interventional trials, phase 2, phase 3 or phase 2/3, with a final status of
COMPLETED, TERMINATED or WITHDRAWN. Estimated size: ~60k trials.

## Labels (targets)
| Label | Definition | Use |
|---|---|---|
| `is_failed` | 1 if `overallStatus` in (TERMINATED, WITHDRAWN), else 0 | Classification target |
| `enrollment_months` | months from start date to primary completion date (COMPLETED trials only) | Regression target |

## Leakage policy (ADR-0003)
**Leakage** = a feature that contains information the model would *not* have at prediction time.
It makes test scores look great and real use fail.

The API returns the trial **as it looks today**, not on the start day. So:

| Allowed (known at start) | Banned as features (known only later) |
|---|---|
| phase, conditions, intervention types | `whyStopped` (analysis only) |
| sponsor class, allocation, masking, primary purpose | completion dates, last update dates |
| start date (year, month) | results, `hasResults` |
| planned enrollment (only when type = ESTIMATED; rare on finished trials, see note) | actual enrollment (type = ACTUAL) |
| eligibility (age range, sex, healthy volunteers) | `overallStatus` (it is the label) |
| countries, number of sites (see residual risk) | any field updated after start |

**Note on enrollment:** the API overwrites the planned count with the actual count when a trial ends.
In a 1,000-trial sample, only 35 finished trials still had an ESTIMATED count. So planned enrollment is
mostly unavailable without leakage (ADR-0003).

**Residual risk (ADR-0005):** sites and conditions can be edited after the start date, and API v2
has no historical snapshots. We document this in the model card instead of hiding it.

A pytest test checks that no banned column reaches the feature table.

## Chronological split (ADR-0004)
| Split | Start date | Purpose |
|---|---|---|
| train | before 2014 | fit models |
| validation | 2014–2015 | tune hyperparameters |
| test | 2016–2018 | final, untouched evaluation |

**Why not after 2018?** Trials that started recently and already have a final status are mostly
the ones that **failed fast**. Long, successful trials are still running. Including them would bias
the test set toward failures. **New word: censoring** = we don't know the final outcome yet.

All dates live in `params.yaml`, so we can change them without touching code.

## Storage layout (S3 data lake)
```
s3://trialsentinel-<account>-data/
├── raw/ingest_date=YYYY-MM-DD/trials.parquet       # bronze: as downloaded + ingested_at (UTC)
├── quarantine/ingest_date=YYYY-MM-DD/bad_rows.parquet  # rows that failed validation
├── processed/ingest_date=YYYY-MM-DD/trials_clean.parquet  # silver: cleaned + labels
└── features/version=<git_sha>/features.parquet     # gold: model-ready
```
Raw data is **never changed**, only appended to. Every step reads one layer and writes the next.
