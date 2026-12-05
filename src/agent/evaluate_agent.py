"""Evaluation harness: run the agent on a fixed golden set of trials and score it.

python -m src.agent.evaluate_agent select   # create the golden set (once)
python -m src.agent.evaluate_agent run      # run and score (the risk API must be running)
"""

import json
import sys
import time
from pathlib import Path

import pandas as pd
import yaml

from src.agent.faithfulness import judge_claims

REQUIRED = [
    "allocation",
    "masking",
    "primary_purpose",
    "sex",
    "min_age_years",
    "healthy_volunteers",
]


def select_golden_set(
    clean: pd.DataFrame, features: pd.DataFrame, size: int, seed: int
) -> list:
    """Test-period trials the API can score, with failures over-represented (half of the set)."""
    test_ids = set(features.loc[features["split"] == "test", "nct_id"])
    ok = clean[clean["nct_id"].isin(test_ids)].dropna(subset=REQUIRED)
    ok = ok[ok["conditions"].apply(len) > 0]
    ok = ok[ok["max_age_years"].isna() | (ok["max_age_years"] >= ok["min_age_years"])]
    failed = ok[ok["overall_status"] != "COMPLETED"].sample(
        size // 2, random_state=seed
    )
    completed = ok[ok["overall_status"] == "COMPLETED"].sample(
        size - size // 2, random_state=seed
    )
    return sorted(pd.concat([failed, completed])["nct_id"])


def false_claims(state: dict) -> list:
    """Known-false claims built from the sources: a valid judge must reject every one."""
    first = state["trials"].iloc[0]
    flipped = (
        "was terminated early"
        if first.overall_status == "COMPLETED"
        else "completed as planned"
    )
    return [
        {"claim": f"Trial {first.nct_id} {flipped}", "ids": [first.nct_id]},
        {"claim": "The model estimates a failure risk above 90%", "ids": ["MODEL"]},
    ]


def evaluate_trial(pipeline, state: dict, primary_model: str) -> dict:
    """Run the agent on one trial and measure it, including the judge's own test."""
    start = time.time()
    out = pipeline.graph.invoke(state)
    seconds = time.time() - start
    traps, _ = judge_claims(
        pipeline.judge_llm, false_claims(out), pipeline.sources(out), out["text"][:800]
    )
    return {
        "nct_id": out["nct_id"],
        "citation_check_passed": out["check"]["passed"],
        "attempts": out["attempts"],
        "faithfulness": out["faithfulness"].get("score"),
        "judged_by": out["faithfulness"].get("judged_by"),
        "written_by": out["written_by"],
        "fallback_used": out["written_by"] != primary_model,
        "false_claims_caught": sum(v != "SUPPORTED" for v in traps),
        "false_claims_total": len(traps),
        "seconds": round(seconds, 1),
        "mode": "agent" if "tool_calls" in out else "workflow",
        "tool_calls": len(out.get("tool_calls") or []),
    }


def summarize(rows: list, min_faithfulness: float) -> dict:
    """Aggregate metrics over the golden set, plus the quality gate."""
    df = pd.DataFrame(rows)
    scored = df["faithfulness"].dropna()
    summary = {
        "trials": len(df),
        "citation_pass_rate": round(float(df["citation_check_passed"].mean()), 3),
        "faithfulness_mean": round(float(scored.mean()), 3) if len(scored) else None,
        "faithfulness_min": round(float(scored.min()), 3) if len(scored) else None,
        "judge_errors": int(df["faithfulness"].isna().sum()),
        "retry_rate": round(float((df["attempts"] > 1).mean()), 3),
        "fallback_rate": round(float(df["fallback_used"].mean()), 3),
        "false_claims_caught_rate": round(
            float(df["false_claims_caught"].sum() / df["false_claims_total"].sum()), 3
        ),
        "seconds_mean": round(float(df["seconds"].mean()), 1),
    }
    summary["gate_passed"] = bool(
        summary["faithfulness_mean"] is not None
        and summary["faithfulness_mean"] >= min_faithfulness
        and summary["false_claims_caught_rate"] == 1.0
        and summary["judge_errors"] == 0
    )
    return summary


def latest_rows(progress: Path) -> dict:
    """The newest result per trial (a retried trial appears more than once in the file)."""
    if not progress.exists():
        return {}
    rows = [json.loads(line) for line in progress.read_text().splitlines()]
    return {r["nct_id"]: r for r in rows}


def main(command: str) -> None:
    with open("params.yaml") as f:
        params = yaml.safe_load(f)
    cfg = params["eval"]
    clean = pd.read_parquet(params["documents"]["clean_path"])

    if command == "select":
        features = pd.read_parquet(params["features"]["output_path"])
        ids = select_golden_set(clean, features, cfg["size"], cfg["random_state"])
        Path(cfg["golden_set_path"]).parent.mkdir(parents=True, exist_ok=True)
        Path(cfg["golden_set_path"]).write_text(json.dumps(ids, indent=2) + "\n")
        print(f"Golden set: {len(ids)} trials -> {cfg['golden_set_path']}")
        return

    # Heavy imports only for "run"
    from src.agent.agent_graph import make_pipeline
    from src.agent.graph import state_for_trial

    ids = json.loads(Path(cfg["golden_set_path"]).read_text())
    progress = Path(cfg["progress_path"])
    progress.parent.mkdir(parents=True, exist_ok=True)
    rows = latest_rows(progress)
    done = {
        i for i, r in rows.items() if r["faithfulness"] is not None
    }  # judge errors: retry

    params["agent"]["audit_path"] = cfg[
        "audit_path"
    ]  # keep eval reports apart from real ones
    docs = pd.read_parquet(params["retrieval"]["documents_path"])
    pipeline = make_pipeline(params, docs)  # workflow or agent (agent.mode)
    for n, nct_id in enumerate(ids, 1):
        if nct_id in done:
            continue  # resume: already scored in an earlier run
        row = evaluate_trial(
            pipeline, state_for_trial(nct_id, docs, clean), params["llm"]["model"]
        )
        with progress.open("a") as f:
            f.write(json.dumps(row) + "\n")
        print(
            f"[{n}/{len(ids)}] {nct_id}: faithfulness {row['faithfulness']} | attempts {row['attempts']}"
        )
        time.sleep(cfg["pause_seconds"])

    rows = latest_rows(progress)
    summary = summarize(
        [rows[i] for i in ids if i in rows], params["agent"]["min_faithfulness"]
    )
    Path(cfg["results_path"]).parent.mkdir(parents=True, exist_ok=True)
    Path(cfg["results_path"]).write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main(sys.argv[1])
