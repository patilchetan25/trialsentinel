"""Tools the agent may call (Step 6). The LLM chooses what to look for; the code keeps the rules."""

import httpx
import pandas as pd
from langchain_core.tools import tool

from src.agent.prompts import format_model_results, format_trial
from src.serving.secrets import auth_headers


def summary_line(row) -> str:
    """One search hit, short: the source header plus the trial's title (first line of its text)."""
    return format_trial(row).split("\n")[0] + " | " + row.text.split("\n")[0][:150]


class TrialTools:
    """Tools bound to ONE new trial: its leakage cutoff and its risk inputs are fixed in code."""

    def __init__(self, search, reranker, state: dict, k: int, top_n: int, api_url: str):
        self.search, self.reranker, self.state = search, reranker, state
        self.k, self.top_n, self.api_url = k, top_n, api_url
        self.found = {}  # nct_id -> row: every trial a search returned (= what may be cited)
        self.model_results = None  # the risk API's answer, once asked
        self.calls = []  # audit trail: each tool call with its argument

    def search_trials(self, query: str) -> str:
        s = self.state
        # The LLM picks the words; the cutoff date and the excluded ID always come from the state
        hits = self.search.search(query, s["start_date"], s["nct_id"], k=self.k)
        top = self.reranker.rerank(query, hits, self.top_n)
        for _, row in top.iterrows():
            self.found[row.nct_id] = row
        self.calls.append(
            {"tool": "search_trials", "query": query, "found": list(top["nct_id"])}
        )
        return (
            "\n".join(summary_line(row) for _, row in top.iterrows())
            or "No trials found."
        )

    def trial_details(self, nct_id: str) -> str:
        self.calls.append({"tool": "trial_details", "nct_id": nct_id})
        # No fishing: only trials a search already returned
        if nct_id not in self.found:
            return f"{nct_id} is not available: open only trials returned by search_trials."
        return format_trial(self.found[nct_id])  # the same text the judge sees later

    def risk_model(self) -> str:
        self.calls.append({"tool": "risk_model"})
        if self.model_results is None:  # ask the API once, then reuse the answer
            self.model_results = self._ask_api()
        return self.model_results

    def _ask_api(self) -> str:
        """The risk API's prediction and explanation for this trial's own inputs."""
        api, trial = self.api_url, self.state["trial"]
        predict = httpx.post(
            f"{api}/predict", json=trial, timeout=30, headers=auth_headers()
        ).json()
        explain = httpx.post(
            f"{api}/explain?top_k=3", json=trial, timeout=30, headers=auth_headers()
        ).json()
        return format_model_results(predict, explain)

    def trials(self) -> pd.DataFrame:
        """Every trial found so far, as one table (for the citation check, judge and log)."""
        # The agent searched nothing: an empty table with the needed columns
        if not self.found:
            return pd.DataFrame(columns=["nct_id", "hybrid_rank", "rerank_score"])
        return pd.DataFrame(list(self.found.values()))

    def as_langchain_tools(self) -> list:
        """The three methods as LangChain tools. The docstrings are what the LLM reads."""

        @tool
        def search_trials(query: str) -> str:
            """Find earlier clinical trials similar to the query. Use short, specific queries,
            such as a drug name, a disease, or a design ('placebo-controlled phase 3').
            Returns one line per trial: NCT ID, start date, phase, sponsor, status, stop reason, title."""
            return self.search_trials(query)

        @tool
        def trial_details(nct_id: str) -> str:
            """Read the description of one trial returned by search_trials (e.g. 'NCT01234567')."""
            return self.trial_details(nct_id)

        @tool
        def risk_model() -> str:
            """Get the risk model's failure risk, expected duration and top factors for the new trial."""
            return self.risk_model()

        return [search_trials, trial_details, risk_model]
