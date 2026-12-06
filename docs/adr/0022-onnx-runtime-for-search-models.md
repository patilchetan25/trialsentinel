# ADR-0022: ONNX Runtime instead of PyTorch for the search models

**Status:** Accepted (built and deployed). Extends ADR-0017.

**Context.** The worker used PyTorch (through sentence-transformers) for two small models: the query embedding
(MiniLM) and the cross-encoder reranker. On Lambda, the first report after a deployment took about three minutes; the
logs showed Python spending about 85 seconds importing libraries before the app even started, most of it PyTorch,
read lazily from a 763 MB container image.

**Decision.** Run both models on ONNX Runtime with the `tokenizers` library, using the official ONNX exports from the
models' Hugging Face repositories, baked into the worker image; no PyTorch in the worker. Both use the pre-optimized
`model_O2.onnx` graphs. Every option was measured before it was chosen:
- ONNX vs PyTorch: vectors cosine 1.000000 (the stored document vectors stay valid), rerank scores within 0.00001,
  the same top-8 order; `model_O2` gives identical scores to the plain export and reranks about 28% faster.
- Rejected because they change the results: a 256-token text limit (top-8 overlap 4.9 of 8; the top trial changed
  in 63% of 30 queries), int8 quantization (the top trial changed in 17%), fewer rerank candidates (23% of the final
  top-8 come from ranks 31-50). Length-sorted batching was rejected as useless: 77% of pairs hit the 512-token limit.
- Speed was judged on Lambda, not the laptop: on Apple silicon PyTorch's CPU path uses Apple's matrix unit and was
  faster, and emulated x86 timing isn't representative.

**Consequences.** Worker image 763 → 430 MB, Python ready about 20 s after start instead of about 93 s, a cold report
about 1.5-2.5 minutes instead of about 3, reranking 10.2 → 5.6 s on Lambda. The offline embedding stage still uses
sentence-transformers (same vectors). Reading the model files from the image is now the largest part of a cold start;
downloading them from S3 like the data (154 MB in 1.4 s) is the next step.
