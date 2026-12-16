"""Isolated process entry point for one persisted training job."""
from __future__ import annotations

import argparse
import os
import time
import uuid

from sqlalchemy import select

from app.core import database
from app.models import TrainingJob
from app.api.training import run_training_job


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--worker-token", required=True)
    args = parser.parse_args()
    job_id = uuid.UUID(args.job_id)
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        with database.SessionLocal() as db:
            job = db.scalar(select(TrainingJob).where(TrainingJob.id == job_id).with_for_update())
            if job is None:
                return
            if job.worker_pid == os.getpid() and job.worker_token == args.worker_token:
                break
            if getattr(job.status, "value", job.status) in {"cancelled", "completed", "partially_completed", "failed"}:
                return
        time.sleep(0.05)
    else:
        raise RuntimeError("Training worker registration was not committed by the API")
    run_training_job(job_id)


if __name__ == "__main__":
    main()
