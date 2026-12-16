# Autonomous ML Engineer

Shared MLOps workspace: React + TypeScript web, Kotlin + Jetpack Compose Android, FastAPI backend, PostgreSQL, scikit-learn/XGBoost, and MLflow.

## Prerequisites

- Docker Desktop or Docker Engine with the Compose plugin (recommended for the full stack).
- For local development: Python 3.13, Node.js 20 with npm, PostgreSQL 17, and a JDK 17 installation.
- For Android: Android Studio with Android SDK Platform 37 and an emulator or physical device. The checked-in Gradle wrapper uses Gradle 9.5.0; Android Gradle Plugin is 9.0.0.
- Git and enough disk for uploaded CSVs, PostgreSQL, and model/MLflow artifacts.

Do not copy `.venv`, `node_modules`, `.gradle`, Android build outputs, or local `.env` files between computers. Install dependencies on the destination computer from the tracked manifests. The frontend uses `package-lock.json` with `npm ci`; backend Python requirements use bounded version ranges rather than a complete lockfile.

## Fresh machine: Docker Compose

Clone the repository, create a private environment file, and set a unique JWT secret and database password:

```bash
git clone <repository-url>
cd AutonomusMl
cp backend/.env.example backend/.env
```

Edit `backend/.env`. Use a JWT secret with at least 32 characters and replace the PostgreSQL password. The `DATABASE_URL` value is overridden inside Compose to use the `db` service. Compose overrides `MLFLOW_TRACKING_URI` to `http://mlflow:5000`, while local backend development uses `http://localhost:5001`.

Start the services and apply database migrations (the API container applies migrations before starting):

```bash
docker compose --env-file backend/.env up -d --build
docker compose --env-file backend/.env ps
curl -fsS http://localhost:8000/
curl -fsSI http://localhost:5173/
```

Open the web app at <http://localhost:5173>, FastAPI docs at <http://localhost:8000/docs>, and MLflow at <http://localhost:5001>. PostgreSQL application data, uploaded files, and MLflow artifacts use persistent named volumes. Keep `backend/.env` private and out of source control.

Useful operations:

```bash
docker compose --env-file backend/.env logs -f api
docker compose --env-file backend/.env logs -f mlflow
docker compose --env-file backend/.env down
```

`down` preserves named volumes. Do not use `docker compose down -v` unless you intentionally want to delete the databases and user artifacts.

## Local development

### Backend

Start PostgreSQL 17 and create an application database. In `backend/`, create `.env` from `.env.example`, set `DATABASE_URL` for your PostgreSQL role, and set a private `JWT_SECRET_KEY`.

```bash
cd backend
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

The Alembic history upgrades existing supported databases without resetting them. On a fresh non-Compose database, create the database and role first. `UPLOAD_DIR` is a configurable storage root; the database stores portable storage keys rather than source-machine absolute paths.

### Web

In another terminal:

```bash
cd frontend
npm ci
cp .env.example .env.local
npm run dev
```

The browser uses the same-origin `/api` path. `VITE_API_PROXY_TARGET` defaults to `http://localhost:8000` for host development; Compose sets it to `http://api:8000` inside its web container. Do not put a developer-specific host address in committed source.

### Android

Open `android/` in Android Studio, install the SDK platform and build tools for API 37, then run the `app` configuration. The debug default `http://10.0.2.2:8000/` targets a host backend from the standard Android emulator.

For another emulator or a physical device, supply a reachable backend URL as a Gradle property. A physical device must use the development computer's reachable LAN address or a deployed HTTPS URL, and the host firewall must permit the API port:

```bash
cd android
./gradlew testDebugUnitTest assembleDebug -PAPI_BASE_URL=http://192.168.1.20:8000/
```

Replace the example LAN address with the computer's current address. Release builds default to a deliberately invalid placeholder; configure an HTTPS `API_BASE_URL` before building a release. Android and web sign in to the same backend account.

## Backend tests and schema checks

Run backend tests from `backend/` after configuring `.env` and applying migrations:

```bash
.venv/bin/python -m pytest -q
alembic current
alembic check
```

The default unit-test fixture uses in-memory SQLite. PostgreSQL is required to verify transactional submission locking, concurrent requests, PostgreSQL enum migrations, and deployment behavior. The process-restart test also requires a disposable PostgreSQL test database configured with `POSTGRES_TEST_DATABASE_URL`.

Training jobs run in bounded isolated Python worker processes when PostgreSQL is used. The API persists the worker PID and a unique process token, verifies the process identity before signalling it, waits for termination, and escalates from graceful termination to forced termination after a bounded timeout. SQLite is retained as a synchronous test path and does not exercise subprocess cancellation.

## Dataset, model, and MLflow state transfer

Copying source code alone does **not** transfer user accounts, PostgreSQL records, datasets, saved model files, or MLflow experiment history. Back up all of these as one consistent transfer set. Stop writes/training while taking the backups.

For Compose, dump both databases using the configured PostgreSQL role, and archive the two storage volumes:

```bash
docker compose --env-file backend/.env exec -T db pg_dump -U autonomous_ml -Fc autonomous_ml > autonomous_ml.dump
docker compose --env-file backend/.env exec -T db pg_dump -U autonomous_ml -Fc mlflow_tracking > mlflow_tracking.dump
docker run --rm -v autonomusml_dataset_files:/data:ro -v "$PWD:/backup" alpine tar -czf /backup/dataset_files.tar.gz -C /data .
docker run --rm -v autonomusml_mlflow_artifacts:/data:ro -v "$PWD:/backup" alpine tar -czf /backup/mlflow_artifacts.tar.gz -C /data .
```

Compose volume names can be prefixed with the project name. Check actual names with `docker volume ls` and substitute them above. Store backups encrypted with access controls; they contain private datasets and model outputs.

Restore into a compatible deployment by creating the databases, restoring each custom-format dump with `pg_restore`, and extracting each archive into its matching persistent volume before starting the API/MLflow services. Keep the application database and uploaded/model files from the same backup point. Apply newer Alembic migrations after restoring an older supported snapshot. Never load model artifacts from an untrusted source.

Serialized scikit-learn/XGBoost pipelines should be restored with compatible Python, scikit-learn, XGBoost, NumPy, and joblib versions. Pickle/joblib formats are not guaranteed portable across library versions or CPU architectures; preserve the environment manifest and validate restored models before serving predictions.

## MLflow details

Compose runs MLflow at <http://localhost:5001> and uses `http://mlflow:5000` for API-to-tracking traffic. MLflow metadata uses the separate `mlflow_tracking` PostgreSQL database; artifacts live in the persistent `mlflow_artifacts` volume. On a fresh PostgreSQL volume, the init script creates the tracking database. On an already initialized volume, init scripts do not rerun; provision the tracking database administratively before starting MLflow if it is missing.

MLflow runs are tracking records, not application saved models. Users explicitly save a completed candidate into Models; retraining saves create new versions and preserve older versions. MLflow outages do not invalidate an application candidate that was successfully persisted.
