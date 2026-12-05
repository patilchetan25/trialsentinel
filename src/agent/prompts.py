"""The report prompt: strict rules that force short, cited, evidence-only risk reports."""

from langchain_core.prompts import ChatPromptTemplate

SYSTEM_PROMPT = """You write short, factual risk reports about planned clinical trials for clinical operations teams.

Rules:
1. Use ONLY the information inside <model_results> and <similar_trials>. Never use outside knowledge,
   and never speculate about causes that are not written in the sources.
2. Every bullet point and every sentence with a fact must END with its source in square brackets:
   a trial ID like [NCT01234567], or [MODEL] for the model's numbers. Write the ID only inside brackets.
3. Only cite IDs that appear in <similar_trials>. Never invent an ID.
4. When a similar trial was terminated or withdrawn, state its "Why stopped" reason if one is given;
   if none is given, write "reason not reported".
5. Similar trials can differ from the new trial (other disease, drug or population). Say so when they do.
6. If the evidence is weak or missing, write "Not enough evidence" instead of guessing.
7. Describe model factors in plain words (for example, "industry sponsor", "phase 2 design").
8. This is decision support: never recommend stopping, approving or changing a trial.

Format (Markdown):
## Summary
2-3 sentences: the model's risk and duration, and what the most similar trials show.
## What happened to similar trials
One bullet per relevant trial: what it studied, its outcome, and why it stopped (if it did).
## Risk factors
Bullets from the model's top factors and from the similar trials.
## Limitations
1-3 bullets about gaps in the evidence (for example, few closely matching trials).

End with exactly: "Decision support only: a human reviews every decision." """

HUMAN_PROMPT = """<new_trial>
{new_trial}
</new_trial>

<model_results>
{model_results}
</model_results>

<similar_trials>
{similar_trials}
</similar_trials>

Write the risk report."""

# The agent (Step 6) gets the same rules; its sources are what its tools returned
AGENT_SYSTEM_PROMPT = (
    SYSTEM_PROMPT.replace(
        "inside <model_results> and <similar_trials>", "returned by your tools"
    ).replace("that appear in <similar_trials>", "that your tools returned")
    + """

How to work:
- Call risk_model once. [MODEL] means its numbers.
- Call search_trials with 2-3 short, different queries (for example the drug, the disease, the design).
- Use trial_details only when a trial's summary line is not enough.
- Then write the report."""
)

AGENT_PROMPT = ChatPromptTemplate.from_messages(
    [
        ("system", AGENT_SYSTEM_PROMPT),
        (
            "human",
            "<new_trial>\n{new_trial}\n</new_trial>\n\nResearch with your tools, then write the risk report.",
        ),
    ]
)

REPORT_PROMPT = ChatPromptTemplate.from_messages(
    [("system", SYSTEM_PROMPT), ("human", HUMAN_PROMPT)]
)


def format_trial(row) -> str:
    """One similar trial as a source block: ID, facts, outcome, reason, and text."""
    header = (
        f"[{row.nct_id}] started {row.start_date.date()} | phase {row.phase}"
        f" | sponsor {row.sponsor_class} | status {row.overall_status}"
    )
    if (
        isinstance(row.why_stopped, str) and row.why_stopped.strip()
    ):  # NaN is NOT a reason
        header += f" | Why stopped: {row.why_stopped}"
    return f"{header}\n{row.text[:500]}"  # first 500 characters: title + summary start


def format_model_results(predict: dict, explain: dict) -> str:
    """The API's answers as one short paragraph the model cites as [MODEL]."""
    rng = predict["months_range"]
    factors = "; ".join(
        f"{f['feature']}={f['value']} ({f['shap']:+.2f})"
        for f in explain["top_features"]
    )
    return (
        f"Failure risk: {predict['risk_score']:.1%} (average trial: 14.5%). "
        f"Duration if completed: likely {rng['low']:.0f}-{rng['high']:.0f} months "
        f"(middle {predict['predicted_months']:.0f}). "
        f"Top factors (SHAP; + raises risk, - lowers it): {factors}"
    )
