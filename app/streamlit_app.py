"""TrialSentinel dashboard: risk, duration and a cited evidence report for a planned trial.

streamlit run app/streamlit_app.py   # needs the risk API (port 8000) and the agent service (8001)
"""

from datetime import date

import api_client as api
import pandas as pd
import streamlit as st

AVERAGE_RISK = (
    0.145  # failure risk of an average trial, the same reference the report uses
)
EXAMPLE_TITLE = (
    "Oral GLP-1 receptor agonist versus placebo in adults with type 2 diabetes"
)
EXAMPLE_TEXT = (
    "A randomized, double-blind, placebo-controlled phase 2 study of a once-daily oral GLP-1 "
    "receptor agonist in adults with type 2 diabetes inadequately controlled on metformin."
)

st.set_page_config(page_title="TrialSentinel", page_icon="🧪", layout="wide")
st.title("TrialSentinel")
st.caption(
    "Early risk signals for phase 2-3 clinical trials, with cited evidence from earlier trials."
)

with st.sidebar:
    st.header("Services")
    for name, base in [("Risk API", api.RISK_API), ("Agent service", api.AGENT_API)]:
        status = api.health(base)
        st.write(f"{'🟢' if status else '🔴'} {name}")
        if status and "mode" in status:
            st.caption(f"report mode: {status['mode']}")

try:
    opts = (
        api.options()
    )  # every dropdown comes from the API: the UI can't send unknown values
except api.ServiceError as error:
    st.error(
        f"Risk API not reachable ({error}). "
        "Start it with `uvicorn src.serving.app:app --port 8000`."
    )
    st.stop()

st.header("1. The planned trial")
with st.form("trial"):
    c1, c2, c3 = st.columns(3)
    trial = {
        "phase": c1.selectbox("Phase", opts["phase"]),
        "sponsor_class": c1.selectbox("Sponsor class", opts["sponsor_class"]),
        "allocation": c2.selectbox("Allocation", opts["allocation"]),
        "masking": c2.selectbox("Masking", opts["masking"]),
        "primary_purpose": c3.selectbox("Primary purpose", opts["primary_purpose"]),
        "sex": c3.selectbox("Sex", opts["sex"]),
    }
    trial["intervention_types"] = st.multiselect(
        "Intervention types", opts["intervention_types"], default=["DRUG"]
    )
    conditions = st.text_input("Conditions (comma-separated)", "Type 2 Diabetes")
    a1, a2, a3 = st.columns(3)
    trial["min_age_years"] = a1.number_input("Minimum age (years)", 0, 150, 18)
    max_age = a2.number_input("Maximum age (years, 0 = no limit)", 0, 150, 75)
    trial["healthy_volunteers"] = a3.checkbox("Healthy volunteers")
    assess_clicked = st.form_submit_button("Assess risk")

trial["conditions"] = [c.strip() for c in conditions.split(",") if c.strip()]
trial["max_age_years"] = max_age or None  # 0 means "no upper limit"

if assess_clicked:
    st.session_state.pop("evidence", None)  # an old report would describe another trial
    try:
        st.session_state.assessment = api.assess(trial) | {"trial": trial}
    except api.ServiceError as error:
        st.error(f"Assessment failed: {error}")

assessment = st.session_state.get("assessment")
if assessment:
    predict, factors = assessment["predict"], assessment["explain"]["top_features"]
    rng = predict["months_range"]
    m1, m2 = st.columns(2)
    m1.metric(
        "Failure risk (terminated or withdrawn)",
        f"{predict['risk_score']:.1%}",
        f"{predict['risk_score'] - AVERAGE_RISK:+.1%} vs average trial",
        delta_color="inverse",  # higher risk shows red
    )
    m2.metric(
        "Duration if completed",
        f"{rng['low']:.0f}-{rng['high']:.0f} months",
        f"middle estimate {predict['predicted_months']:.0f} months",
        delta_color="off",
    )
    st.subheader("What drives this score")
    st.caption("SHAP values: + raises the risk, - lowers it.")
    # value mixes text (PHASE2) and numbers (18.0): show it as text, one type per column
    st.dataframe(pd.DataFrame(factors).astype({"value": str}), hide_index=True)

st.header("2. Evidence report")
if not assessment:
    st.info("Assess the trial first; the report uses the same trial details.")
    st.stop()

with st.form("report"):
    title = st.text_input("Title", EXAMPLE_TITLE)
    description = st.text_area(
        "Description (used to find similar earlier trials)", EXAMPLE_TEXT
    )
    start = st.date_input("Planned start date", date.today())
    report_clicked = st.form_submit_button("Write evidence report")

if report_clicked:
    new_trial = {
        "trial": assessment["trial"],
        "title": title,
        "description": description,
        "start_date": start.isoformat(),
    }
    progress = st.empty()
    with st.spinner(
        "Searching earlier trials and writing a cited report (30-120 s)..."
    ):
        try:
            if api.reports_are_async():  # deployed: a queued job, polled until done
                result = api.report_async(
                    new_trial,
                    on_update=lambda status: progress.caption(
                        f"Report status: {status}"
                    ),
                )
            else:  # local: the agent service answers directly
                result = api.report(new_trial)
            # stored as "evidence", not "report": the report form already uses that key
            st.session_state.evidence = result
        except api.ServiceError as error:
            st.error(f"Report failed: {error}")

report = st.session_state.get("evidence")
if report:
    faith = report["faithfulness"]
    r1, r2, r3 = st.columns(3)
    r1.metric(
        "Citation check", "passed" if report["citation_check"]["passed"] else "failed"
    )
    r2.metric(
        "Faithfulness",
        "not checked" if faith["score"] is None else f"{faith['score']:.0%}",
    )
    r3.metric("Attempts", report["attempts"])
    st.markdown(report["report"])
    if faith["not_supported"]:
        with st.expander(
            f"{len(faith['not_supported'])} claim(s) the checker could not verify"
        ):
            for claim in faith["not_supported"]:
                st.write(
                    f"- {claim['verdict']}: {claim['claim']} (cited: {', '.join(claim['ids'])})"
                )
    if faith["error"]:
        st.warning(f"Faithfulness check unavailable: {faith['error']}")
    st.markdown(
        "**Sources:** "
        + ", ".join(
            f"[{i}](https://clinicaltrials.gov/study/{i})" for i in report["sources"]
        )
    )
    st.caption(f"Request {report['request_id']} | written by {report['written_by']}")

st.divider()
st.caption("Decision support only: a human reviews every decision.")
