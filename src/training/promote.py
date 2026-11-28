"""Registry gate: register the new model; make it champion only if it is better."""

import json

import mlflow
import yaml
from mlflow import MlflowClient
from mlflow.exceptions import MlflowException


def should_promote(candidate: float, baseline: float, champion: float | None) -> bool:
    """Promote only if the candidate beats the baseline AND the current champion."""
    beats_champion = champion is None or candidate > champion
    return candidate > baseline and beats_champion


def champion_score(client: MlflowClient, name: str, metric: str) -> float | None:
    """Test score of the current champion, or None if there is no champion yet."""
    try:
        version = client.get_model_version_by_alias(name, "champion")
    except MlflowException:
        return None  # first run ever: no champion exists yet
    return client.get_run(version.run_id).data.metrics[f"test_{metric}"]


def main() -> None:
    """Register the candidate; move the champion alias only if the gate passes."""
    with open("params.yaml") as f:
        cfg = yaml.safe_load(f)["promote"]
    with open(cfg["candidate_metrics"]) as f:
        candidate = json.load(f)["test"][cfg["metric"]]
    with open(cfg["baseline_metrics"]) as f:
        baseline = json.load(f)["test"][cfg["metric"]]
    with open(cfg["run_id_path"]) as f:
        run_id = f.read().strip()

    mlflow.set_tracking_uri("sqlite:///mlflow.db")
    client = MlflowClient()
    champion = champion_score(client, cfg["model_name"], cfg["metric"])
    version = mlflow.register_model(f"runs:/{run_id}/model", cfg["model_name"]).version

    promoted = should_promote(candidate, baseline, champion)
    if promoted:
        client.set_registered_model_alias(cfg["model_name"], "champion", version)
    gate = "passed" if promoted else "rejected"
    client.set_model_version_tag(cfg["model_name"], version, "gate", gate)

    decision = {
        "version": int(version),
        "candidate": candidate,
        "baseline": baseline,
        "champion_before": champion,
        "promoted": promoted,
    }
    print(decision)
    with open(cfg["decision_path"], "w") as f:
        json.dump(decision, f, indent=2)


if __name__ == "__main__":
    main()
