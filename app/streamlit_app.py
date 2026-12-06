"""TrialSentinel dashboard: risk, duration and a cited evidence report for a planned trial.

streamlit run app/streamlit_app.py   # needs the risk API (port 8000) and the agent service (8001)
"""

from datetime import date

import api_client as api
import pandas as pd
import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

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

try:
    api.use_settings(
        st.secrets
    )  # Streamlit Cloud: the app's secrets hold the API address and token
except StreamlitSecretNotFoundError:
    pass  # locally there is no secrets file: environment variables or the defaults apply

with st.sidebar:
    st.header("Services")
    services = [("Risk API", api.risk_api())]
    if not api.reports_are_async():  # locally the agent service is a separate address
        services.append(("Agent service", api.agent_api()))
    for name, base in services:
        status = api.health(base)
        st.write(f"{'🟢' if status else '🔴'} {name}")
        if status and "mode" in status:
            st.caption(f"report mode: {status['mode']}")
    if api.reports_are_async():
        st.caption(
            "Reports are queued jobs: you can close the page and come back with its link."
        )


def render_report(report: dict) -> None:
    """A finished report: checks, the text, unverified claims, sources and its request ID."""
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
    sources = ", ".join(
        f"[{i}](https://clinicaltrials.gov/study/{i})" for i in report["sources"]
    )
    st.markdown(f"**Sources:** {sources}")
    st.caption(f"Request {report['request_id']} | written by {report['written_by']}")


def follow_job(job_id: str) -> None:
    """Wait for a queued report, showing its status; the job ID stays in the page link."""
    status_line = st.empty()
    with st.spinner("Waiting for the report (usually 1-3 minutes)..."):
        try:
            st.session_state.evidence = api.wait_for_report(
                job_id,
                on_update=lambda s: status_line.caption(api.STATUS_TEXT.get(s, s)),
            )
        except api.ServiceError as error:
            st.warning(
                f"{error}. The job is saved: keep this page's link and open it again later."
            )


# Opened with a job link (?job=...): show that report, no form needed.
# Only for a freshly opened link: once the user assesses a trial, the page belongs to that trial.
fresh_visit = (
    "evidence" not in st.session_state and "assessment" not in st.session_state
)
if "job" in st.query_params and fresh_visit:
    st.header("Your report")
    follow_job(st.query_params["job"])
    if "evidence" in st.session_state:
        render_report(st.session_state.evidence)
    st.stop()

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
    st.query_params.pop("job", None)  # and so would the old job link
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
    st.caption(
        "The search for similar earlier trials uses the conditions above plus this text: "
        "name the disease and the drug, and describe the design."
    )
    title = st.text_input(
        "Title", placeholder=EXAMPLE_TITLE
    )  # the example is only a grey hint
    description = st.text_area("Description", placeholder=EXAMPLE_TEXT)
    start = st.date_input("Planned start date", date.today())
    report_clicked = st.form_submit_button("Write evidence report")

if report_clicked and (len(title.strip()) < 5 or len(description.strip()) < 20):
    st.warning(
        "Please describe the trial: a title and a description of at least 20 characters."
    )
    report_clicked = False

if report_clicked:
    new_trial = {
        "trial": assessment["trial"],
        "title": title,
        "description": description,
        "start_date": start.isoformat(),
    }
    if (
        api.reports_are_async()
    ):  # deployed: a queued job; its ID goes into the page link
        try:
            job_id = api.submit_report(new_trial)
        except api.ServiceError as error:
            st.error(f"Report failed: {error}")
        else:
            st.query_params["job"] = job_id
            st.caption(
                f"Report job {job_id}: you can bookmark this page and come back later."
            )
            follow_job(job_id)
    else:  # local: the agent service answers directly
        with st.spinner(
            "Searching earlier trials and writing a cited report (30-120 s)..."
        ):
            try:
                # stored as "evidence", not "report": the report form already uses that key
                st.session_state.evidence = api.report(new_trial)
            except api.ServiceError as error:
                st.error(f"Report failed: {error}")

if st.session_state.get("evidence"):
    render_report(st.session_state.evidence)

st.divider()
st.caption("Decision support only: a human reviews every decision.")
