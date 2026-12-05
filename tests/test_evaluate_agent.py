"""Evaluation harness logic: false-claim traps, latest result per trial, and the quality gate."""

import json

import pandas as pd

from src.agent.evaluate_agent import false_claims, latest_rows, summarize


def row(nct_id, faithfulness, caught=2, attempts=1, fallback=False):
    return {
        "nct_id": nct_id,
        "citation_check_passed": True,
        "attempts": attempts,
        "faithfulness": faithfulness,
        "fallback_used": fallback,
        "false_claims_caught": caught,
        "false_claims_total": 2,
        "seconds": 10.0,
    }


def test_false_claim_flips_the_outcome_of_a_completed_trial():
    trials = pd.DataFrame([{"nct_id": "NCT00000001", "overall_status": "COMPLETED"}])
    claims = false_claims({"trials": trials})
    assert claims[0] == {
        "claim": "Trial NCT00000001 was terminated early",
        "ids": ["NCT00000001"],
    }
    assert claims[1]["ids"] == ["MODEL"]


def test_latest_row_per_trial_wins(tmp_path):
    progress = tmp_path / "progress.jsonl"
    progress.write_text(
        "\n".join(json.dumps(r) for r in [row("A", None), row("A", 0.9)]) + "\n"
    )
    assert latest_rows(progress)["A"]["faithfulness"] == 0.9


def test_gate_passes_only_when_every_rule_holds():
    assert summarize([row("A", 0.9), row("B", 0.86)], min_faithfulness=0.85)[
        "gate_passed"
    ]
    assert not summarize([row("A", 0.9), row("B", 0.7)], 0.85)[
        "gate_passed"
    ]  # mean too low
    assert not summarize([row("A", 0.95, caught=1)], 0.85)[
        "gate_passed"
    ]  # judge missed a lie
    assert not summarize([row("A", 0.95), row("B", None)], 0.85)[
        "gate_passed"
    ]  # judge error
