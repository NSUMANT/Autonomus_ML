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

#### Android companion scope

Android is the lightweight companion for Home, saved Models, Training activity, and Notifications. It supports authenticated model prediction using the backend's feature schema and retraining using the saved model's source dataset and configuration. Account settings remain available. Initial pipeline configuration, dataset/preprocessing management, candidate comparison, and drift analytics stay in the web application; Android does not run an ML inference engine or a separate copy of training logic. Training and notification state is read from the shared backend.

The Models screen refreshes the authenticated backend collection on entry and on demand. It replaces the whole list only after a successful fetch, deduplicates by model ID, sorts by the newest saved version, and keeps the previous list visible on failure. Training Activity shows each persisted candidate's allow-listed scalar metrics and lets the user save a completed candidate through the same artifact-checked, duplicate-protected `POST /models` endpoint used by web. Saving never retrains a candidate. Its confirmed Clear All action dismisses only terminal jobs from the Android Training Activity using a separate per-user persisted visibility flag; jobs, experiments, artifacts, saved models, notifications, and web monitoring visibility remain unchanged, and active jobs are retained. Notifications support mark read, mark all read, individual dismissal, and confirmed clear all; backend visibility flags preserve audit events and prevent dismissed alerts from returning.

Android also posts native Android notifications for newly observed training lifecycle events while the authenticated app is open and synchronizing. Drift events are excluded. The notification channel is `Training updates`; Android 13+ permission is requested and permission denial leaves in-app notifications available. Event IDs deduplicate notifications, and tapping one opens Training Activity focused on its job. Polling is stopped while the app is backgrounded. **Closed-app/background push delivery is not implemented or verified:** this repository contains no Firebase Android configuration, device-token registration API, Firebase Admin sender, or service credentials. Do not treat these local native notifications as FCM. Completing push requires a Firebase project and Android app entry for `com.autonomousml.engine`, placing the downloaded `google-services.json` in `android/app/`, adding the Google Services/Firebase Messaging Android integration and token refresh registration, adding an authenticated backend device-token register/unregister API plus a Firebase Admin event dispatcher, and setting the server's `GOOGLE_APPLICATION_CREDENTIALS` to a mounted service-account secret path. Keep the service account JSON outside the repository and APK. Credentials alone will not enable push until the missing token and sender code is added and tested.

#### Android visual design

The Android client uses an editorial scientific visual system: warm off-white surfaces, near-black primary actions and text, thin dividers, a serif display face, readable sans-serif body text, and monospace technical labels. Home, Models, Training, Alerts, prediction, authentication, and dialogs share the same Compose theme and flat components. Model and training content remains backend-derived; Home uses the supplied orbital logo. Typography files are bundled locally under `android/app/src/main/res/font/` so the UI works offline. Their SIL Open Font License notices are included in `android/app/src/main/assets/fonts/licenses/` (Cormorant Garamond, Inter, IBM Plex Mono). The Compose editor preview is `EditorialHomePreview` in `ui/components/EditorialComponents.kt`.

#### Android brand assets

The official supplied orbital mark is preserved unchanged at `logo/Screenshot 2026-12-18 at 12.52.56 AM.png`. Run `java -Djava.awt.headless=true scripts/generate_android_brand_assets.java` from the repository root to detect/crop the white sphere from screenshot margins and regenerate transparent black/white logo PNGs, adaptive foreground/monochrome PNGs, and density-specific legacy launcher icons. The cropped source is written beside the original as `logo/autonomousml_orbit_cropped.png`; generated Android files are under `android/app/src/main/res/`. The app uses a simplified three-orbit vector for adaptive monochrome/splash and native notification small icons. System notifications created by Android use this white alpha-mask icon. The manifest also declares the default FCM icon for compatibility, but Firebase Messaging is not configured in this repository, so this metadata does not enable FCM delivery.

#### Android backend connection

All Android debug builds use the fixed URL http://127.0.0.1:8000/. The same APK works on physical devices and emulators through ADB reverse. There is no LAN mode, endpoint selector, or fallback. Release builds use only a configured HTTPS API_BASE_URL.

ADB reverse rules belong to one device serial. Android Studio's checked-in app (with backend setup) run configuration runs :app:setupAndroidDebug before launch. That task checks FastAPI /, /docs, and /health/ready (including api_version 1 and database readiness), then establishes and device-probes a separate mapping for every authorized online device:

    adb devices -l
    scripts/setup_android_debug.sh --start-backend
    # Or explicitly select devices; repeat --serial for each target.
    scripts/setup_android_debug.sh --serial <vivo-serial> --serial <emulator-serial>
    adb -s <serial> reverse --list

Install Platform Tools through Android Studio SDK Manager or brew install android-platform-tools. The setup script detects ADB in PATH and standard macOS SDK locations, skips unauthorized/offline devices, and fails if an explicitly requested serial is unavailable. PostgreSQL remains private to the Compose network. --start-backend starts only the existing db, mlflow, and api services; it does not delete volumes or interrupt healthy services.

Android Studio runs its Before Launch task only when Studio starts the app. To recover mappings after reopening an installed app, unplugging USB, restarting an emulator, or restarting ADB, use the optional host watcher:

    python3 scripts/android_debug_watcher.py --install
    python3 scripts/android_debug_watcher.py --status
    # Stop/remove the optional watcher:
    python3 scripts/android_debug_watcher.py --uninstall

The watcher reacts to ADB device events and also checks each authorized device's reverse rule every 30 seconds, so it repairs a removed mapping even if the device stayed online. It logs to ~/Library/Logs/autonomousml-android-debug-watcher.log. It runs only after the developer explicitly installs it and does not start/restart Docker services. If FastAPI is stopped, start it with the documented setup workflow; the watcher can then restore mappings. Run python3 scripts/android_debug_watcher.py --run in a terminal for a temporary foreground watcher.

No hosted deployment is configured by this repository. Release Android builds require an HTTPS backend URL:

    cd android
    ./gradlew assembleRelease '-PAPI_BASE_URL=https://<deployed-api-host>/'

A durable deployment needs an HTTPS reverse proxy/load balancer; a managed PostgreSQL database with private networking, backups, and tested restores; API containers with enough CPU/RAM and bounded worker capacity for ML training; persistent dataset/model storage (or private object storage); and persistent MLflow metadata and artifacts. Keep database/JWT/Firebase credentials in server-side secret configuration, never in the APK. Back up PostgreSQL, dataset storage, model/artifact storage and MLflow metadata as a coordinated set. Validate model artifact compatibility after restores. No public service or paid infrastructure is provisioned here.

The login screen shows compact backend status and Retry Connection; no connection-mode selector is present. The app checks readiness on startup and foreground, rechecks after Android network availability, and performs bounded foreground recovery because ADB reverse changes are not reported as Android network events. Failed read-only GET/HEAD calls have only bounded transient retries; writes such as training, retraining, cancellation and saving are never automatically replayed. Existing workspace data remains available in memory during a temporary outage and is refreshed when health recovers; no cross-user disk cache is used. The saved session is retained on network failure and cleared only on an authentication 401.

Debug Logcat (adb -s <serial> logcat -s BackendApi:D BackendConnection:D) reports the effective URL, sanitized path and error class, never tokens or request bodies. A refused loopback connection means that device's reverse mapping is absent or the host API is unavailable. Run the setup script or keep the watcher installed; localhost cannot reach a Mac that is off or a backend that is stopped. Use a hosted HTTPS backend for an independently reachable production service.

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
