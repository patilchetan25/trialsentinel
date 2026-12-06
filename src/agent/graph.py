"""The report pipeline as a LangGraph graph.

retrieve -> rerank -> model (risk API over HTTP) -> write (Gemini) -> check citations
-> (rewrite once if the check fails) -> judge faithfulness -> log
"""

import json
import operator
import re
import sys
import time
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, TypedDict

import httpx
import numpy as np
import pandas as pd
import yaml
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import END, START, StateGraph

from src.agent.faithfulness import (
    build_judge,
    extract_claims,
    faithfulness_score,
    judge_claims,
)
from src.agent.llm import build_llm, make_model
from src.agent.prompts import REPORT_PROMPT, format_model_results, format_trial
from src.agent.rerank import Reranker
from src.agent.retrieval import HybridSearch
from src.serving.secrets import auth_headers

# A citation block at the END of a line: [NCT01234567], [MODEL], or [NCT…, NCT…]
ENDS_WITH_CITATION = re.compile(r"\[(?:NCT\d{8}|MODEL)[^\]]*\]\.?\s*$")


class ReportState(TypedDict, total=False):
    """The shared state that flows through every node."""

    nct_id: str | None  # the trial being explained (never retrieved or cited)
    trial: dict  # start-day fields for the risk API
    text: str  # the trial's description (the search query)
    start_date: pd.Timestamp  # only trials that started before this are allowed
    candidates: pd.DataFrame
    trials: pd.DataFrame
    model_results: str
    report: str
    written_by: str
    check: dict
    attempts: int
    faithfulness: dict
    tool_calls: list  # agent mode only (declared here: LangGraph passes a node only its typed keys)
    request_id: str  # the audit log's ID for this report (returned by the API)
    timings: Annotated[
        dict, operator.or_
    ]  # seconds per step; each node adds its own entry


def check_citations(report: str, allowed_ids: set, own_id: str | None) -> dict:
    """Rule-based citation check (no LLM): what the report cites, and what it breaks."""
    cited = set(re.findall(r"NCT\d{8}", report))
    bullets = [
        line.strip() for line in report.splitlines() if line.strip()[:1] in ("*", "-")
    ]
    uncited = [b for b in bullets if not ENDS_WITH_CITATION.search(b)]
    problems = []
    if cited - allowed_ids:
        problems.append(
            f"cites IDs that were not provided: {sorted(cited - allowed_ids)}"
        )
    if own_id and own_id in cited:
        problems.append("cites the trial being assessed (not allowed)")
    if "[MODEL]" not in report:
        problems.append("never cites [MODEL]")
    if uncited:
        problems.append(f"{len(uncited)} bullet point(s) do not end with a citation")
    if "Decision support only" not in report:
        problems.append("missing the closing decision-support sentence")
    return {"passed": not problems, "problems": problems, "cited_ids": sorted(cited)}


class ReportPipeline:
    """Holds the heavy resources (indexes, models) and builds the LangGraph graph."""

    def __init__(self, params: dict, docs: pd.DataFrame):
        rcfg, self.cfg, lcfg = params["retrieval"], params["agent"], params["llm"]
        self.startup_timings = {}  # seconds per part, to see what makes a cold start slow
        with self.timing(
            "search_indexes"
        ):  # BM25 over all documents + vectors + query model
            self.search = HybridSearch(docs, rcfg)
        with self.timing("reranker"):
            self.reranker = Reranker(rcfg["reranker_model"], rcfg["onnx_file"])
        with self.timing("llm_clients"):
            self.llm = build_llm(lcfg)
            self.judge_llm = build_judge(make_model, lcfg)
        self.k, self.top_n = rcfg["candidates"], rcfg["top_n"]
        self.graph = self._build()

    # ---- nodes: each takes the state and returns only what it adds ----
    def retrieve(self, state: ReportState) -> dict:
        found = self.search.search(
            state["text"], state["start_date"], state["nct_id"], k=self.k
        )
        return {"candidates": found}

    def rerank(self, state: ReportState) -> dict:
        return {
            "trials": self.reranker.rerank(
                state["text"], state["candidates"], self.top_n
            )
        }

    def model(self, state: ReportState) -> dict:
        api = self.cfg["api_url"]
        predict = httpx.post(
            f"{api}/predict", json=state["trial"], timeout=30, headers=auth_headers()
        ).json()
        explain = httpx.post(
            f"{api}/explain?top_k=3",
            json=state["trial"],
            timeout=30,
            headers=auth_headers(),
        ).json()
        return {"model_results": format_model_results(predict, explain)}

    def write(self, state: ReportState) -> dict:
        messages = REPORT_PROMPT.format_messages(
            new_trial=state["text"][:800],
            model_results=state["model_results"],
            similar_trials="\n\n".join(
                format_trial(r) for r in state["trials"].itertuples()
            ),
        )
        if (
            state.get("check") and not state["check"]["passed"]
        ):  # retry: show what was wrong
            problems = "; ".join(state["check"]["problems"])
            messages += [
                AIMessage(state["report"]),
                HumanMessage(
                    f"Your report broke these rules: {problems}. Rewrite it, fixing them."
                ),
            ]
        response = self.llm.invoke(messages)
        return {
            "report": response.text,
            "written_by": response.response_metadata.get("model_name", "unknown"),
            "attempts": state.get("attempts", 0) + 1,
        }

    def check(self, state: ReportState) -> dict:
        allowed = set(state["trials"]["nct_id"])
        return {"check": check_citations(state["report"], allowed, state["nct_id"])}

    def sources(self, state: ReportState) -> dict:
        """Every source the report may cite, by ID: the trials plus the model's results."""
        sources = {r.nct_id: format_trial(r) for r in state["trials"].itertuples()}
        sources["MODEL"] = state["model_results"]
        return sources

    def judge(self, state: ReportState) -> dict:
        """LLM-as-judge: is each cited claim supported by its sources? (never crashes the run)"""
        sources = self.sources(state)
        claims = extract_claims(state["report"])
        try:
            verdicts, judged_by = judge_claims(
                self.judge_llm, claims, sources, new_trial=state["text"][:800]
            )
        # Deliberately broad: a judge failure (rate limit, network, bad output) must not
        # lose the report; the error is recorded in the audit log instead.
        except Exception as error:  # noqa: BLE001
            return {"faithfulness": {"score": None, "error": str(error)[:300]}}
        return {
            "faithfulness": {
                "score": faithfulness_score(verdicts),
                "judged_by": judged_by,
                "claims": [c | {"verdict": v} for c, v in zip(claims, verdicts)],
            }
        }

    def decide(self, state: ReportState) -> str:
        """After the check: rewrite once if it failed, otherwise go to the log."""
        if state["check"]["passed"] or state["attempts"] >= self.cfg["max_attempts"]:
            return "done"
        return "retry"

    def log(self, state: ReportState) -> dict:
        """Audit trail: one JSON line per report (inputs, sources, model, checks, output)."""
        record = {
            "request_id": str(uuid.uuid4()),
            "timestamp": datetime.now(UTC).isoformat(),
            "nct_id": state["nct_id"],
            "model_results": state["model_results"],
            "sources": state["trials"][
                ["nct_id", "hybrid_rank", "rerank_score"]
            ].to_dict("records"),
            "written_by": state["written_by"],
            "attempts": state["attempts"],
            "check": state["check"],
            "faithfulness": state.get("faithfulness"),
            "tool_calls": state.get("tool_calls"),  # agent mode only: how it researched
            "timings": state.get("timings"),  # seconds per step, to find what is slow
            "report": state["report"],
        }
        self.write_audit(record)
        return {"request_id": record["request_id"]}

    def write_audit(self, record: dict) -> None:
        """Append one JSON line to the local audit file (the cloud worker writes to S3 instead)."""
        path = Path(self.cfg["audit_path"])
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as f:
            f.write(json.dumps(record, default=str) + "\n")

    @contextmanager
    def timing(self, part: str):
        """Record how long one startup part takes."""
        start = time.perf_counter()
        yield
        self.startup_timings[part] = round(time.perf_counter() - start, 2)

    def timed(self, name: str):
        """The node, wrapped so it also records how many seconds it took (summed over retries)."""
        node = getattr(self, name)

        def run(state):
            start = time.perf_counter()
            update = node(state) or {}
            spent = (
                time.perf_counter()
                - start
                + (state.get("timings") or {}).get(name, 0.0)
            )
            return update | {"timings": {name: round(spent, 2)}}

        return run

    def _build(self):
        g = StateGraph(ReportState)
        for name in ["retrieve", "rerank", "model", "write", "check", "judge", "log"]:
            g.add_node(name, self.timed(name))
        g.add_edge(START, "retrieve")
        g.add_edge("retrieve", "rerank")
        g.add_edge("rerank", "model")
        g.add_edge("model", "write")
        g.add_edge("write", "check")
        g.add_conditional_edges(
            "check", self.decide, {"retry": "write", "done": "judge"}
        )
        g.add_edge("judge", "log")
        g.add_edge("log", END)
        return g.compile()


def state_for_trial(
    nct_id: str, docs: pd.DataFrame, clean: pd.DataFrame
) -> ReportState:
    """Build the starting state for an existing trial, as if it were new on its start day."""
    doc = docs.set_index("nct_id").loc[nct_id]
    c = clean.set_index("nct_id").loc[nct_id]

    def value(x):
        return None if x is None or (isinstance(x, float) and np.isnan(x)) else x

    trial = {
        "phase": c.phase,
        "sponsor_class": c.sponsor_class,
        "allocation": c.allocation,
        "masking": c.masking,
        "primary_purpose": c.primary_purpose,
        "sex": c.sex,
        "intervention_types": list(c.intervention_types),
        "conditions": list(c.conditions),
        "min_age_years": value(c.min_age_years),
        "max_age_years": value(c.max_age_years),
        "healthy_volunteers": bool(c.healthy_volunteers),
    }
    return {
        "nct_id": nct_id,
        "trial": trial,
        "text": doc.text,
        "start_date": doc.start_date,
    }


def main(nct_id: str) -> None:
    """Write a cited risk report for one trial (the risk API must be running)."""
    with open("params.yaml") as f:
        params = yaml.safe_load(f)
    docs = pd.read_parquet(params["retrieval"]["documents_path"])
    clean = pd.read_parquet(params["documents"]["clean_path"])
    pipeline = ReportPipeline(params, docs)
    result = pipeline.graph.invoke(state_for_trial(nct_id, docs, clean))
    print(result["report"])
    print(f"\n--- written by {result['written_by']} | attempts {result['attempts']}")
    print(f"--- citation check: {result['check']}")
    faith = result["faithfulness"]
    print(
        f"--- faithfulness: {faith.get('score')} (judged by {faith.get('judged_by')})"
    )
    for c in faith.get("claims", []):
        if c["verdict"] != "SUPPORTED":
            print(f"    {c['verdict']}: {c['claim'][:90]}")


if __name__ == "__main__":
    main(sys.argv[1])
