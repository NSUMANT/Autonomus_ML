# Autonomous ML Engineer

Shared MLOps workspace with a React + TypeScript web client, a Kotlin + Jetpack Compose Android client, and a FastAPI/PostgreSQL backend.

## Backend and PostgreSQL (local development)

1. Start PostgreSQL and create a database owned by your local account, for example:

   ```bash
   createdb autonomous_ml
   ```

2. Create and configure the backend environment file (do not commit it):

   ```bash
   cd backend
   cp .env.example .env
   ```

   Set `DATABASE_URL` to your PostgreSQL connection string and replace `JWT_SECRET_KEY` with a random secret of at least 32 characters. For a local role using peer/trust authentication, for example: `postgresql+psycopg://YOUR_LOCAL_USER@localhost:5432/autonomous_ml`.

3. Install dependencies, apply migrations, and run FastAPI:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements-dev.txt
   alembic upgrade head
   uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
   ```

The interactive API documentation is at <http://localhost:8000/docs>.

### Backend tests

After applying migrations, run backend unit and process-restart integration tests against the local PostgreSQL database:

```bash
cd backend
DATABASE_URL="postgresql+psycopg://YOUR_LOCAL_USER@localhost:5432/autonomous_ml" \
POSTGRES_TEST_DATABASE_URL="postgresql+psycopg://YOUR_LOCAL_USER@localhost:5432/autonomous_ml" \
JWT_SECRET_KEY="your-local-secret-of-at-least-32-characters" \
UPLOAD_DIR="./data/uploads" \
.venv/bin/python -m pytest -q
```

The integration test starts and stops FastAPI processes, checks cross-user dataset isolation, and confirms the owner can still list/download the original file after an API restart.

Uploaded CSV files are stored under `UPLOAD_DIR`; database rows store only a server-side storage key and metadata. The API supports registration/login/current user and user-owned dataset upload/list/detail/delete/download. Access tokens are bearer JWTs and expire after the configured interval.

### Docker Compose (provided, not verified in this environment)

Docker is not installed in the development environment, so Compose has not been run or tested here. To use it on a Docker-enabled machine:

```bash
cp backend/.env.example backend/.env
# Set a private JWT_SECRET_KEY and POSTGRES_PASSWORD in backend/.env
docker compose --env-file backend/.env up --build
```

Compose defines persistent PostgreSQL and CSV-storage volumes. The API container runs Alembic migrations before starting Uvicorn.

## Web client

```bash
cd frontend
npm install
cp .env.example .env.local
npm run dev
```

The default API URL is `http://localhost:8000`. Sign up or sign in using the shared backend account; dataset records load from the authenticated API.

## Android client

Open the `android/` directory in Android Studio, start the `Medium_Phone_API_37.0` emulator, and run the `app` configuration. The default debug API URL targets the host through `10.0.2.2:8000`. Override it for another emulator/device with a Gradle property, e.g. `-PAPI_BASE_URL=http://192.168.1.10:8000/`. Release builds use a non-working placeholder URL unless you configure an HTTPS API URL with the same property. Access tokens are held in memory and require signing in again after a full app restart.

For a command-line build, from `android/` run:

```bash
./gradlew testDebugUnitTest assembleDebug
```

## API outline

- `POST /auth/register` — create a user; returns public user details.
- `POST /auth/login` — return an access token and public user.
- `GET /auth/me` — return the authenticated user.
- `POST /datasets/upload` — multipart CSV upload; metadata only is returned.
- `GET /datasets` — list only the authenticated user's dataset metadata; CSV rows are not included.
- `GET /datasets/{dataset_id}` — retrieve owned dataset metadata.
- `GET /datasets/{dataset_id}/file` — download the original CSV for visualization; ownership is enforced.
- `DELETE /datasets/{dataset_id}` — delete the owned dataset and stored original.

Training and candidate lifecycle endpoints are listed in FastAPI `/docs`. Each selected algorithm creates an application candidate record and, when MLflow is available, a corresponding MLflow run.

## MLflow tracking (Docker Compose)

The Compose stack includes an MLflow tracking server at <http://localhost:5001> (container port 5000). FastAPI uses the internal URI `http://mlflow:5000`; local backend processes can use `MLFLOW_TRACKING_URI=http://localhost:5001`. `MLFLOW_EXPERIMENT_PREFIX` controls the classification/regression experiment names.

MLflow metadata is stored in the separate PostgreSQL database `mlflow_tracking`; application records and ownership remain in `autonomous_ml`. On a fresh PostgreSQL volume, `docker/postgres-init/01-create-mlflow-db.sh` creates the tracking database using the configured `POSTGRES_USER` and existing PostgreSQL credentials. The server's artifact directory is persisted in the `mlflow_artifacts` volume and served through MLflow's artifact proxy. PostgreSQL data remains in `postgres_data`.

Start or rebuild the full stack with:

```bash
docker compose up -d --build
```

Each algorithm candidate is logged as its own MLflow run, tagged with the application training job, candidate, user, dataset/version, task, and target identifiers. Parameters, numeric evaluation metrics, fitted pipeline/preprocessor artifacts, and evaluation JSON are logged. Tracking failures are added to the job execution log and do not invalidate successfully persisted application training results. MLflow runs are not saved application models; users must still explicitly save candidates in Pipeline. MLflow run details are available through ownership-checked `GET /training/jobs/{job_id}/mlflow` and `GET /training/candidates/{candidate_id}/mlflow` routes.

For an existing PostgreSQL Docker volume, the init script does not run again automatically. Create the isolated database once using an administrative PostgreSQL connection before starting MLflow:

```sql
CREATE DATABASE mlflow_tracking OWNER autonomous_ml;
```

Do not put database passwords in source files. Configure `POSTGRES_PASSWORD` in the deployment environment and keep `.env` files private.
