"""Temporary live API integration probe used for the JSON persistence fix."""
import json
import time
import urllib.error
import urllib.request
import uuid

from sklearn.datasets import load_diabetes, load_iris

BASE = "http://localhost:8000"


def call(path, payload=None, token=None, multipart=None):
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if multipart:
        boundary = f"----LiveTraining{uuid.uuid4().hex}"
        name, filename, content = multipart
        body = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; '
            f'filename="{filename}"\r\nContent-Type: text/csv\r\n\r\n'.encode()
            + content
            + f"\r\n--{boundary}--\r\n".encode()
        )
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    elif payload is not None:
        body = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    else:
        body = None
    request = urllib.request.Request(
        BASE + path, data=body, headers=headers, method="POST" if body is not None else "GET"
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            data = response.read()
            return json.loads(data) if data else None
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"{path}: {error.code}: {error.read().decode()}") from error


def main():
    email = f"live-{uuid.uuid4().hex[:10]}@example.com"
    call("/auth/register", {"username": email.split("@")[0], "email": email, "password": "live-test-password-123"})
    token = call("/auth/login", {"email": email, "password": "live-test-password-123"})["access_token"]
    outcomes = {}
    cases = [
        ("classification", load_iris, ["Logistic Regression", "Decision Tree", "Random Forest", "Support Vector Machine", "XGBoost"]),
        ("regression", load_diabetes, ["Linear Regression", "Decision Tree Regressor", "Random Forest Regressor", "Support Vector Regressor", "XGBoost Regressor"]),
    ]
    for problem, loader, algorithms in cases:
        dataset = loader(as_frame=True)
        frame = dataset.frame.copy()
        if problem == "classification":
            frame["target"] = [str(dataset.target_names[int(value)]).title() for value in dataset.target]
        upload = call(
            "/datasets/upload", token=token,
            multipart=("file", f"{problem}.csv", frame.to_csv(index=False).encode()),
        )
        created = call("/training/jobs", {
            "dataset_id": upload["id"], "target_column": "target", "problem_type": problem,
            "algorithms": algorithms, "preprocessing_enabled": True,
            "preprocessing_config": {"impute_missing": True}, "test_size": 0.2, "random_state": 42,
        }, token=token)
        job_id = created["id"]
        job = call(f"/training/jobs/{job_id}", token=token)
        deadline = time.monotonic() + 180
        while job["status"] in ("pending", "running") and time.monotonic() < deadline:
            time.sleep(1)
            job = call(f"/training/jobs/{job_id}", token=token)
        if job["status"] in ("pending", "running"):
            raise RuntimeError(f"{problem} did not reach a terminal state")
        comparison = call(f"/training/jobs/{job_id}/comparison", token=token)
        runs = call(f"/training/jobs/{job_id}/mlflow", token=token)["runs"]
        candidate = next(item for item in job["experiments"] if item["status"] == "completed")
        saved = call("/models", {"experiment_id": candidate["id"], "name": f"Live {problem}"}, token)
        schema = call(f"/models/{saved['id']}/prediction-schema", token=token)
        row = frame.iloc[-1].drop("target").to_dict() if problem == "classification" else frame.iloc[0].drop("target").to_dict()
        prediction = call(f"/models/{saved['id']}/predict", {"rows": [row]}, token)
        if problem == "classification":
            expected = frame.iloc[-1]["target"]
            if prediction["predictions"][0] != expected:
                raise AssertionError(f"Expected original class label {expected!r}; got {prediction['predictions'][0]!r}")
            if set(prediction["probabilities"][0]) != set(frame["target"].unique()):
                raise AssertionError("Probability keys do not match original classification labels")
        outcomes[problem] = {
            "job_status": job["status"], "progress": job["progress_percentage"],
            "candidates": [{
                "algorithm": item["algorithm"], "status": item["status"],
                "metrics": {key: value for key, value in item["metrics"].items()
                            if isinstance(value, (int, float))},
                "artifact": bool(item["model_artifact_path"]),
                "run_id": item["mlflow_run_id"],
            } for item in job["experiments"]],
            "logged_stages": sorted({entry["stage"] for entry in job["execution_logs"] if "stage" in entry}),
            "comparison_primary_metric": comparison["primary_metric"],
            "mlflow_available_runs": sum(item.get("available", False) for item in runs),
            "saved_model_id": saved["id"], "version_count": len(saved["versions"]),
            "prediction_count": len(prediction["predictions"]), "feature_count": len(schema["features"]),
            "prediction": prediction["predictions"][0],
            "probability_labels": list(prediction["probabilities"][0]) if prediction["probabilities"] else [],
        }
    print(json.dumps(outcomes, allow_nan=False))


if __name__ == "__main__":
    main()
