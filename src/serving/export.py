"""Export the champion for serving: LightGBM text model + JSON metadata (no pandas/MLflow needed)."""

import json
from pathlib import Path

import mlflow
import yaml
from mlflow import MlflowClient


def main() -> None:
    """Write the risk and duration champions as LightGBM text models + JSON metadata."""
    with open("params.yaml") as f:
        cfg = yaml.safe_load(f)["export"]

    mlflow.set_tracking_uri("sqlite:///mlflow.db")
    version = MlflowClient().get_model_version_by_alias(cfg["model_name"], "champion")
    model = mlflow.pyfunc.load_model(f"models:/{cfg['model_name']}@champion")
    bundle = model.unwrap_python_model().bundle

    out = Path(cfg["output_dir"])
    out.mkdir(parents=True, exist_ok=True)
    bundle["model"].booster_.save_model(out / "model.txt")
    meta = {
        "model_name": cfg["model_name"],
        "model_version": version.version,
        "run_id": version.run_id,
        "features": bundle["features"],
        "categories": {col: list(cats) for col, cats in bundle["categories"].items()},
    }
    with open(out / "model_meta.json", "w") as f:
        json.dump(meta, f, indent=2)
    print(f"Exported {cfg['model_name']} v{version.version} -> {out}")
    export_duration(cfg["duration_model_name"], out)


def export_duration(name: str, out: Path) -> None:
    """Write duration_{low,median,high}.txt + duration_meta.json for the duration champion."""
    version = MlflowClient().get_model_version_by_alias(name, "champion")
    bundle = (
        mlflow.pyfunc.load_model(f"models:/{name}@champion")
        .unwrap_python_model()
        .bundle
    )
    for key, model in bundle["models"].items():
        model.booster_.save_model(out / f"duration_{key}.txt")
    meta = {
        "model_name": name,
        "model_version": version.version,
        "run_id": version.run_id,
        "features": bundle["features"],
        "categories": {col: list(cats) for col, cats in bundle["categories"].items()},
        "range_quantiles": bundle["range_quantiles"],
    }
    with open(out / "duration_meta.json", "w") as f:
        json.dump(meta, f, indent=2)
    print(f"Exported {name} v{version.version} -> {out}")


if __name__ == "__main__":
    main()
