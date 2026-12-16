"""Best-effort MLflow adapter; application records remain authoritative."""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from typing import Any

from app.core.config import settings


def start_run(*, job_id: str, candidate_id: str, user_id: str, algorithm: str,
              problem_type: str, dataset_id: str, dataset_version_id: str | None,
              target_column: str, parameters: dict[str, Any]):
    if not settings.mlflow_tracking_uri:
        return None, None, "MLFLOW_TRACKING_URI is not configured"
    try:
        import mlflow
        from mlflow.tracking import MlflowClient
        mlflow.set_tracking_uri(settings.mlflow_tracking_uri)
        client = MlflowClient()
        name = f"{settings.mlflow_experiment_prefix}-{problem_type}"
        experiment = client.get_experiment_by_name(name)
        experiment_id = experiment.experiment_id if experiment else client.create_experiment(name)
        run = client.create_run(experiment_id, tags={
            "training_job_id": job_id, "candidate_id": candidate_id,
            "user_id": user_id, "algorithm": algorithm,
            "problem_type": problem_type, "dataset_id": dataset_id,
            "dataset_version_id": dataset_version_id or "original",
            "target_column": target_column,
            "training_started_at": datetime.now(timezone.utc).isoformat(),
        })
        flat = {"algorithm": algorithm, **parameters}
        for key, value in flat.items():
            if value is None:
                continue
            text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, default=str)
            client.log_param(run.info.run_id, key[:250], str(text)[:500])
        return client, run, None
    except Exception as exc:  # MLflow outage must not stop application training.
        return None, None, f"MLflow run creation failed: {exc}"[:800]


def finish_run(client, run, *, metrics: dict[str, Any] | None = None,
               artifact_paths: list[str] | None = None, error: str | None = None,
               parameters: dict[str, Any] | None = None) -> str | None:
    if client is None or run is None:
        return None
    run_id = run.info.run_id
    try:
        if metrics:
            clean = {k: float(v) for k, v in metrics.items()
                     if isinstance(v, (int, float)) and math.isfinite(float(v))}
            for key, value in clean.items():
                client.log_metric(run_id, key[:250], value)
        for key, value in (parameters or {}).items():
            if value is not None:
                text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, default=str)
                client.log_param(run_id, key[:250], str(text)[:500])
        for path in artifact_paths or []:
            client.log_artifact(run_id, path)
        if error:
            client.set_tag(run_id, "training_error", error[:800])
            client.set_terminated(run_id, status="FAILED")
        else:
            client.set_tag(run_id, "training_completed_at", datetime.now(timezone.utc).isoformat())
            client.set_terminated(run_id, status="FINISHED")
        return None
    except Exception as exc:
        try:
            client.set_tag(run_id, "mlflow_logging_error", str(exc)[:800])
        except Exception:
            pass
        return f"MLflow run logging failed: {exc}"[:800]


def fail_run(client, run, error: str) -> str | None:
    return finish_run(client, run, error=error)
