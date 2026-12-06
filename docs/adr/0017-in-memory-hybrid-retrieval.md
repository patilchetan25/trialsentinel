# ADR-0017: In-memory hybrid retrieval (BM25 + embeddings + RRF + local cross-encoder)

**Status:** Accepted (built). Supersedes ADR-0008. The two models now run on ONNX Runtime (ADR-0022).

**Context.** The corpus is one short document per earlier trial: 79,207 documents. Retrieval must combine exact
terms (drug names) with meaning, and it must apply the leakage filter (only trials that started before the new
trial, never the trial itself) before choosing the top results.

**Decision.** Keep everything in memory: rank-bm25 for keywords, MiniLM sentence embeddings scored with one numpy
matrix product, Reciprocal Rank Fusion (k = 60) to merge the two rankings, and a local cross-encoder
(ms-marco-MiniLM-L-6-v2) to rerank the top 50 down to 8. The filter is a boolean mask applied before ranking. No
vector database.

**Consequences.** Exact scores over the whole corpus in about a second, no external service, and the leakage filter
can't be bypassed by a retriever that filters after taking its top-k. Costs: memory grows with the corpus, and the
models load at service startup (~15 s). A vector database (or S3 Vectors, ADR-0008) becomes worth it at millions of
documents or when several services share one index.
