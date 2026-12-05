# ADR-0016: Two services over HTTP: a risk API and an agent service

**Status:** Accepted (built).

**Context.** The risk model needs LightGBM; the agent needs PyTorch (embeddings and reranker). Loaded in one
process on macOS, their two OpenMP runtimes crash (segmentation fault), even single-threaded.

**Decision.** Run them as separate FastAPI services: the risk API (`src/serving/app.py`, port 8000) and the agent
service (`src/agent/service.py`, port 8001), which calls the risk API over HTTP. The input contract lives in
`src/serving/schemas.py` (pydantic only), so both services share it without importing LightGBM. The Streamlit
dashboard is a client of both.

**Consequences.** Failure isolation (predictions work when the LLM is down), independent scaling (milliseconds vs
~30 seconds per request), and a smaller risk API without PyTorch. Costs: two processes to run, network calls
between them, and clear error mapping (503 when the risk API is unreachable). The test suite loads LightGBM first
on purpose (`tests/conftest.py`), because import order decides whether the crash appears.
