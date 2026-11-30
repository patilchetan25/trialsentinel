"""The rule-based citation check (fast, no LLM or API needed)."""

from src.agent.graph import check_citations

GOOD = """## Summary
Risk is 16.0% [MODEL].
## What happened to similar trials
* A topical sirolimus trial completed [NCT01526356].
* Two trials studied other diseases [NCT00691145, NCT01843998].
Decision support only: a human reviews every decision."""

ALLOWED = {"NCT01526356", "NCT00691145", "NCT01843998"}


def test_good_report_passes():
    result = check_citations(GOOD, ALLOWED, own_id="NCT03363763")
    assert result["passed"], result["problems"]


def test_invented_id_fails():
    bad = GOOD.replace("NCT01526356", "NCT99999999")
    assert not check_citations(bad, ALLOWED, None)["passed"]


def test_citing_itself_fails():
    result = check_citations(GOOD, ALLOWED | {"NCT01526356"}, own_id="NCT01526356")
    assert "cites the trial being assessed (not allowed)" in result["problems"]


def test_bullet_without_citation_fails():
    bad = GOOD.replace("completed [NCT01526356].", "completed.")
    problems = check_citations(bad, ALLOWED, None)["problems"]
    assert any("do not end with a citation" in p for p in problems)
