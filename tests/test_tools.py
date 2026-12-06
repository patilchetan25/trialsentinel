"""Agent tools: the rules (leakage cutoff, allowed IDs, risk inputs) hold whatever the LLM asks."""

import pandas as pd

from src.agent import tools as tools_module
from src.agent.tools import TrialTools

DOCS = pd.DataFrame(
    [
        {
            "nct_id": f"NCT0000000{i}",
            "start_date": pd.Timestamp("2010-01-01"),
            "phase": "PHASE2",
            "sponsor_class": "OTHER",
            "overall_status": "COMPLETED",
            "why_stopped": None,
            "text": f"Trial title {i}\nSummary {i}",
        }
        for i in range(1, 4)
    ]
)
STATE = {
    "nct_id": "NCT09999999",
    "start_date": pd.Timestamp("2017-06-01"),
    "trial": {"phase": "PHASE2"},
    "text": "A new trial",
}


class FakeSearch:
    def __init__(self):
        self.calls = []

    def search(self, query, before, exclude_id, k):
        self.calls.append((query, before, exclude_id, k))
        return DOCS


class FakeReranker:
    def rerank(self, query, candidates, top_n):
        return candidates.head(top_n)


def make_tools(search=None):
    return TrialTools(
        search or FakeSearch(),
        FakeReranker(),
        STATE,
        k=50,
        top_n=2,
        api_url="http://api",
    )


def test_search_always_uses_the_trials_own_cutoff_and_exclusion():
    search = FakeSearch()
    t = make_tools(search)
    out = t.search_trials("any words the LLM picks")
    assert search.calls == [
        ("any words the LLM picks", STATE["start_date"], "NCT09999999", 50)
    ]
    assert set(t.found) == {"NCT00000001", "NCT00000002"}  # top_n = 2
    assert "[NCT00000001]" in out and "Trial title 1" in out


def test_details_only_for_trials_a_search_returned():
    t = make_tools()
    assert "not available" in t.trial_details("NCT00000001")  # nothing searched yet
    t.search_trials("query")
    assert t.trial_details("NCT00000001").startswith("[NCT00000001]")
    # NCT00000003 exists, but no search returned it
    assert "not available" in t.trial_details("NCT00000003")


def test_risk_model_sends_the_trials_own_inputs_once(monkeypatch):
    sent = []

    class FakeHTTP:
        def __init__(self, url):
            self.url = url

        def json(self):
            if "predict" in self.url:
                return {
                    "risk_score": 0.2,
                    "predicted_months": 30,
                    "months_range": {"low": 20, "high": 40},
                }
            return {
                "top_features": [{"feature": "phase", "value": "PHASE2", "shap": 0.1}]
            }

    def fake_post(url, json, timeout, headers):
        sent.append((url, json, headers))
        return FakeHTTP(url)

    monkeypatch.setattr(tools_module.httpx, "post", fake_post)
    monkeypatch.setenv(
        "API_TOKEN", "secret"
    )  # deployed: every call to the risk API carries the token
    t = make_tools()
    first, second = t.risk_model(), t.risk_model()
    assert first == second and "Failure risk: 20.0%" in first
    # Two HTTP calls in total (predict + explain), both with the trial's own inputs
    assert len(sent) == 2 and all(body == STATE["trial"] for _, body, _ in sent)
    assert all(headers == {"x-api-token": "secret"} for _, _, headers in sent)


def test_langchain_tools_and_risk_model_takes_no_arguments():
    lc = {t.name: t for t in make_tools().as_langchain_tools()}
    assert set(lc) == {"search_trials", "trial_details", "risk_model"}
    assert lc["risk_model"].args == {}  # the LLM can't change the trial's features
    assert "query" in lc["search_trials"].args
