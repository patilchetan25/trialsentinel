"""Prompt formatting: stop reasons, NaN handling, and the [MODEL] paragraph."""

import pandas as pd

from src.agent.prompts import REPORT_PROMPT, format_model_results, format_trial


def make_row(why):
    return pd.DataFrame(
        [
            {
                "nct_id": "NCT00000001",
                "start_date": pd.Timestamp("2010-05-01"),
                "phase": "PHASE2",
                "sponsor_class": "OTHER",
                "overall_status": "TERMINATED",
                "why_stopped": why,
                "text": "A trial title",
            }
        ]
    ).iloc[0]


def test_real_stop_reason_is_shown():
    assert "Why stopped: slow accrual" in format_trial(make_row("slow accrual"))


def test_missing_stop_reason_is_not_shown():
    assert "Why stopped" not in format_trial(make_row(float("nan")))


def test_model_results_paragraph():
    text = format_model_results(
        {
            "risk_score": 0.16,
            "predicted_months": 19.4,
            "months_range": {"low": 13.2, "high": 27.0},
        },
        {"top_features": [{"feature": "phase", "value": "PHASE2", "shap": 0.11}]},
    )
    assert "16.0%" in text and "13-27 months" in text and "phase=PHASE2 (+0.11)" in text


def test_prompt_fills_all_placeholders():
    messages = REPORT_PROMPT.format_messages(
        new_trial="X", model_results="Y", similar_trials="Z"
    )
    assert (
        len(messages) == 2
        and "<similar_trials>\nZ\n</similar_trials>" in messages[1].content
    )
