"""The retry loop, proven with a fake LLM (no API key, no network, under a second)."""

import json

import pandas as pd
from langchain_core.messages import HumanMessage

from src.agent.graph import ReportPipeline

BAD = "## Summary\nRisk is moderate.\n* A trial completed.\nDecision support only: a human reviews every decision."
GOOD = (
    "## Summary\nRisk is 16.0% [MODEL].\n* A trial completed [NCT00000001].\n"
    "Decision support only: a human reviews every decision."
)
TRIALS = pd.DataFrame(
    [
        {
            "nct_id": "NCT00000001",
            "start_date": pd.Timestamp("2010-01-01"),
            "phase": "PHASE2",
            "sponsor_class": "OTHER",
            "overall_status": "COMPLETED",
            "why_stopped": None,
            "text": "A similar trial",
            "hybrid_rank": 1,
            "rerank_score": 1.0,
        }
    ]
)


class FakeResponse:
    def __init__(self, text):
        self.text, self.response_metadata = text, {"model_name": "fake-llm"}


class FakeLLM:
    """Returns the given reports in order; remembers every prompt it was sent."""

    def __init__(self, reports):
        self.reports, self.calls = reports, []

    def invoke(self, messages):
        self.calls.append(messages)
        return FakeResponse(self.reports[min(len(self.calls), len(self.reports)) - 1])


class FakeSearch:
    def search(self, *args, **kwargs):
        return TRIALS


class FakeReranker:
    def rerank(self, query, candidates, top_n):
        return candidates


def make_pipeline(llm, audit_path):
    p = ReportPipeline.__new__(
        ReportPipeline
    )  # skip __init__: no indexes, models or key
    p.cfg = {"api_url": "unused", "max_attempts": 2, "audit_path": str(audit_path)}
    p.k, p.top_n = 50, 8
    p.search, p.reranker, p.llm = FakeSearch(), FakeReranker(), llm
    p.model = lambda state: {"model_results": "Failure risk: 16.0%"}  # no HTTP call
    p.judge = lambda state: {
        "faithfulness": {"score": 1.0, "claims": []}
    }  # no judge call
    p.graph = p._build()
    return p


START = {
    "nct_id": "NCT09999999",
    "trial": {},
    "text": "new trial",
    "start_date": pd.Timestamp("2015-01-01"),
}


def test_bad_report_is_rewritten_once_with_feedback(tmp_path):
    llm = FakeLLM([BAD, GOOD])
    out = make_pipeline(llm, tmp_path / "audit.jsonl").graph.invoke(START)
    assert out["attempts"] == 2 and out["check"]["passed"]
    # every step's time is recorded; "write" ran twice, so its time is the sum of both runs
    assert set(out["timings"]) == {
        "retrieve",
        "rerank",
        "model",
        "write",
        "check",
        "judge",
        "log",
    }
    second_prompt = llm.calls[1]
    assert any(
        "broke these rules" in m.content
        for m in second_prompt
        if isinstance(m, HumanMessage)
    )


def test_stops_after_max_attempts_and_logs_the_failure(tmp_path):
    audit = tmp_path / "audit.jsonl"
    out = make_pipeline(FakeLLM([BAD]), audit).graph.invoke(START)  # always bad
    assert out["attempts"] == 2 and not out["check"]["passed"]
    assert json.loads(audit.read_text())["check"][
        "problems"
    ]  # failure is in the audit log
