"""Claim extraction and scoring, with a fake judge (no API calls)."""

from src.agent.faithfulness import (
    Verdict,
    Verdicts,
    extract_claims,
    faithfulness_score,
    judge_claims,
)

REPORT = """## Summary
Risk is 16.0% compared with 14.5% on average [MODEL].
## What happened to similar trials
* A topical sirolimus trial in TSC completed [NCT01526356].
* Two trials studied other diseases than TSC [NCT00691145, NCT01843998].
Decision support only: a human reviews every decision."""


def test_extract_claims_finds_every_cited_line_and_all_ids():
    claims = extract_claims(REPORT)
    assert [c["ids"] for c in claims] == [
        ["MODEL"],
        ["NCT01526356"],
        ["NCT00691145", "NCT01843998"],
    ]
    assert "[" not in claims[1]["claim"]  # citations removed from the claim text


class FakeRaw:
    def __init__(self):
        self.response_metadata = {"model_name": "fake-judge"}


class FakeJudge:
    def invoke(self, prompt):
        parsed = Verdicts(
            verdicts=[
                Verdict(index=0, verdict="SUPPORTED"),
                Verdict(index=1, verdict="CONTRADICTED"),
            ]
        )
        return {"raw": FakeRaw(), "parsed": parsed}


def test_missing_verdict_counts_as_not_supported():
    claims = extract_claims(REPORT)
    verdicts, judged_by = judge_claims(
        FakeJudge(), claims, sources={}, new_trial="A new trial"
    )
    assert verdicts == ["SUPPORTED", "CONTRADICTED", "NOT_SUPPORTED"]
    assert judged_by == "fake-judge"


def test_faithfulness_score():
    assert (
        faithfulness_score(["SUPPORTED", "SUPPORTED", "CONTRADICTED", "NOT_SUPPORTED"])
        == 0.5
    )
    assert faithfulness_score([]) == 0.0


def test_two_sentences_on_one_line_become_two_claims():
    line = "Risk is 16.0% on this model [MODEL]. Most similar trials completed as planned [NCT01526356]."
    assert [c["ids"] for c in extract_claims(line)] == [["MODEL"], ["NCT01526356"]]
