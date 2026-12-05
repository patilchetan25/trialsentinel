# ADR-0008: S3 Vectors + our own BM25 for hybrid retrieval

**Status:** Superseded by ADR-0017 (in-memory hybrid retrieval).

**Context.** We need dense (meaning) + sparse (exact terms like drug names) retrieval.
OpenSearch Serverless does both but has a high minimum monthly cost. S3 Vectors (GA Dec 2025) is
pay-per-use but has no keyword search.

**Decision.** Dense: Bedrock Titan Embeddings V2 → S3 Vectors. Sparse: rank-bm25 index stored as a
file in S3, loaded by the worker Lambda. Merge with Reciprocal Rank Fusion (k = 60), then Bedrock Rerank.

**Consequences.** Very low cost, and we implement RRF ourselves (good to explain in interviews).
The BM25 index must fit in Lambda memory; if the corpus grows a lot, move to OpenSearch.
