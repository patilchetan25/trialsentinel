"""Agent mode, proven with a fake tool-calling LLM (no API key, no network)."""

import json

import pandas as pd
from langchain_core.messages import AIMessage, HumanMessage

from src.agent.agent_graph import LIMIT_MESSAGE, AgentPipeline
from src.agent.prompts import AGENT_SYSTEM_PROMPT
from src.agent.tools import TrialTools
from tests.test_graph_retry import GOOD, START, TRIALS, FakeReranker, FakeSearch


def ask(name, args, call_id):
    """An LLM answer that asks for one tool."""
    return AIMessage(
        content="", tool_calls=[{"name": name, "args": args, "id": call_id}]
    )


def report(text):
    return AIMessage(content=text, response_metadata={"model_name": "fake-llm"})


class FakeToolLLM:
    """Returns the given answers in order (the last one repeats); remembers every prompt."""

    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def invoke(self, messages):
        self.calls.append(messages)
        answer = self.answers[min(len(self.calls), len(self.answers)) - 1]
        # A new message each time, like a real LLM (add_messages replaces a message with a known ID)
        return answer.model_copy(update={"id": None})


def make_agent(tool_llm, audit_path, plain_llm=None, max_tool_steps=6):
    p = AgentPipeline.__new__(AgentPipeline)  # skip __init__: no indexes, models or key
    p.cfg = {
        "api_url": "unused",
        "max_attempts": 2,
        "max_tool_steps": max_tool_steps,
        "audit_path": str(audit_path),
    }
    p.k, p.top_n = 50, 8
    p.search, p.reranker, p.llm = FakeSearch(), FakeReranker(), plain_llm
    p.tool_model = lambda lc_tools: tool_llm
    p.judge = lambda state: {
        "faithfulness": {"score": 1.0, "claims": []}
    }  # no judge call
    p.graph = p._build()
    return p


def test_agent_researches_with_tools_then_writes_a_checked_report(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(TrialTools, "_ask_api", lambda self: "Failure risk: 16.0%")
    llm = FakeToolLLM(
        [
            ask("search_trials", {"query": "drug X"}, "1"),
            ask("risk_model", {}, "2"),
            report(GOOD),
        ]
    )
    audit = tmp_path / "audit.jsonl"
    out = make_agent(llm, audit).graph.invoke(START)
    assert out["check"]["passed"] and out["attempts"] == 1 and out["steps"] == 2
    assert [c["tool"] for c in out["tool_calls"]] == ["search_trials", "risk_model"]
    assert list(out["trials"]["nct_id"]) == list(
        TRIALS["nct_id"]
    )  # found = allowed citations
    logged = json.loads(audit.read_text())
    assert logged["tool_calls"][0] == {
        "tool": "search_trials",
        "query": "drug X",
        "found": ["NCT00000001"],
    }


def test_step_limit_forces_a_report_without_tools(tmp_path):
    always_search = FakeToolLLM([ask("search_trials", {"query": "again"}, "1")])
    plain = FakeToolLLM([report(GOOD)])
    out = make_agent(
        always_search, tmp_path / "a.jsonl", plain, max_tool_steps=2
    ).graph.invoke(START)
    assert (
        out["steps"] == 2 and len(always_search.calls) == 2
    )  # stopped after the limit
    assert out["report"] == GOOD
    assert plain.calls[0][-1].content == LIMIT_MESSAGE  # told to write now


def test_unknown_tool_is_reported_back_not_a_crash(tmp_path):
    llm = FakeToolLLM([ask("delete_database", {}, "1"), report(GOOD)])
    out = make_agent(llm, tmp_path / "a.jsonl").graph.invoke(START)
    tool_reply = next(m for m in out["messages"] if m.type == "tool")
    assert tool_reply.content == "Unknown tool: delete_database"


def test_failed_check_sends_feedback_back_to_the_agent(tmp_path):
    bad = report(
        "## Summary\nNo citations here.\nDecision support only: a human reviews every decision."
    )
    llm = FakeToolLLM([bad, report(GOOD)])
    out = make_agent(llm, tmp_path / "a.jsonl").graph.invoke(START)
    assert out["attempts"] == 2
    feedback = [m for m in llm.calls[1] if isinstance(m, HumanMessage)][-1]
    assert "broke these rules" in feedback.content


def test_agent_prompt_has_no_leftover_workflow_tags():
    assert "<similar_trials>" not in AGENT_SYSTEM_PROMPT
    assert "returned by your tools" in AGENT_SYSTEM_PROMPT
    assert isinstance(START["start_date"], pd.Timestamp)
