# ADR-0015: Google Gemini (free tier) for the agent, with a separate, stronger judge model

**Status:** Accepted (built).

**Context.** The agent needs an LLM to write reports and a way to check them. The project has no paid LLM
budget during development. Bedrock (ADR-0002) needs a deployed AWS setup, and a new AWS account started with a
near-zero Bedrock token quota.

**Decision.** Use Google Gemini's free tier through LangChain (`init_chat_model`), so the provider is
configuration, not code. The writer is a cheap model with a second model as automatic fallback (free-tier limits
are counted per model). Faithfulness is graded by a different, stronger model (LLM-as-judge) with its own fallback,
because a model grading its own output tends to miss its own mistakes. A local NLI model was tested first and
rejected: it caught 4/4 false claims but rejected 8/14 true ones. Every evaluation run also plants known-false
claims that the judge must catch.

**Consequences.** Zero cost, and switching providers is a config change. Costs: free-tier quotas and busy servers
(429/503/504) make runs slow or unavailable at times, so the full 20-trial evaluation is deferred; the evaluation
resumes and retries judge errors. The writer and judge come from the same vendor; a judge from another vendor
(for example on Bedrock) would reduce shared bias further.
