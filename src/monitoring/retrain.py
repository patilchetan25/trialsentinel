"""Retrain when the drift report recommends it. DVC reruns only what changed; the registry gate
then decides whether the new model replaces the champion (a retrain never promotes by itself).

    python -m src.monitoring.retrain                  # only if drift recommends it
    python -m src.monitoring.retrain --force          # retrain anyway
    python -m src.monitoring.retrain --refresh-data   # download the newest trials first
"""

import json
import subprocess
import sys

import yaml


def plan(report: dict, force: bool, refresh_data: bool) -> list:
    """The DVC commands to run (empty list = nothing to do)."""
    if not (report["retrain_recommended"] or force):
        return []
    steps = (
        [["dvc", "repro", "--force", "--single-item", "ingest"]] if refresh_data else []
    )
    return steps + [
        ["dvc", "repro", "export"]
    ]  # export needs both gates -> the whole training chain


def main(args: list) -> None:
    with open("params.yaml") as f:
        params = yaml.safe_load(f)
    with open(params["drift"]["report_path"]) as f:
        report = json.load(f)
    steps = plan(report, "--force" in args, "--refresh-data" in args)
    if not steps:
        print(
            f"No retrain: {report['drifted_share']:.0%} of features drifted (below the threshold)"
        )
        return
    for cmd in steps:
        print("$", " ".join(cmd), flush=True)  # show it before the command's own output
        subprocess.run(cmd, check=True)  # stop at the first failing step
    for path in (
        params["promote"]["decision_path"],
        params["promote_duration"]["decision_path"],
    ):
        with open(path) as f:
            print(path, "->", json.load(f))


if __name__ == "__main__":
    main(sys.argv[1:])
