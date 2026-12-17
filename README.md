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

The Models screen refreshes the authenticated backend collection on entry and on demand. It replaces the whole list only after a successful fetch, deduplicates by model ID, sorts by the newest saved version, and keeps the previous list visible on failure. Training Activity shows each persisted candidate's allow-listed scalar metrics and lets the user save a completed candidate through the same artifact-checked, duplicate-protected `POST /models` endpoint used by web. Saving never retrains a candidate. Notifications support mark read, mark all read, individual dismissal, and confirmed clear all; backend visibility flags preserve audit events and prevent dismissed alerts from returning.

Android also posts native Android notifications for newly observed training lifecycle events while the authenticated app is open and synchronizing. Drift events are excluded. The notification channel is `Training updates`; Android 13+ permission is requested and permission denial leaves in-app notifications available. Event IDs deduplicate notifications, and tapping one opens Training Activity focused on its job. Polling is stopped while the app is backgrounded. **Closed-app/background push delivery is not implemented or verified:** this repository contains no Firebase Android configuration, device-token registration API, Firebase Admin sender, or service credentials. Do not treat these local native notifications as FCM. Completing push requires a Firebase project and Android app entry for `com.autonomousml.engine`, placing the downloaded `google-services.json` in `android/app/`, adding the Google Services/Firebase Messaging Android integration and token refresh registration, adding an authenticated backend device-token register/unregister API plus a Firebase Admin event dispatcher, and setting the server's `GOOGLE_APPLICATION_CREDENTIALS` to a mounted service-account secret path. Keep the service account JSON outside the repository and APK. Credentials alone will not enable push until the missing token and sender code is added and tested.

#### Backend connectivity setup

Debug builds default to `http://127.0.0.1:8000/`. The same URL works on physical devices and emulators after ADB reverse forwarding maps the device loopback port to the Mac. No source edits or per-device APK variants are needed. All Android API services share one Retrofit factory and validated URL; release builds retain HTTPS-only policy, while cleartext is enabled only in the debug manifest.

Start the backend and check it from the Mac:

```bash
curl -fsS http://127.0.0.1:8000/
```

Install ADB through Android Studio SDK Manager or `brew install android-platform-tools`. The setup script locates ADB from PATH or common macOS/Android SDK locations. Connect and authorize devices, then use this repeatable command from the repository root:

```bash
scripts/setup_android_debug.sh --start-backend
```

The script detects the repository root, verifies Docker/Compose services and their health, starts only `db`, `mlflow`, and `api` when `--start-backend` is requested, waits for FastAPI root and docs readiness with a bounded timeout, verifies the host API port, configures all authorized online devices/emulators, and checks each reverse mapping plus a device-side TCP probe. It exits with an actionable error if a required check fails; it never removes containers/volumes, stops other processes, or changes the firewall. Set `--wait-seconds 120` if the first MLflow startup needs more time. To select specific devices when several are attached, repeat `--serial` with exact serials:

```bash
scripts/setup_android_debug.sh --start-backend --serial <physical-device-serial> --serial <emulator-serial>
```

ADB reverse mappings are per device and connection. Rerun the script after unplugging/reconnecting USB, restarting ADB, or restarting an emulator. It does not stop processes or change firewall settings.

##### Physical Android device over USB

Enable USB debugging and authorize the Mac on the phone. The script configures all authorized devices; the explicit commands below target only the physical device when a phone and emulator are both connected:

```bash
curl -fsS http://127.0.0.1:8000/
adb devices -l
adb -d reverse tcp:8000 tcp:8000
adb -d reverse --list
cd android
./gradlew testDebugUnitTest assembleDebug
adb -d install -r app/build/outputs/apk/debug/app-debug.apk
adb -d shell am force-stop com.autonomousml.engine
adb -d shell monkey -p com.autonomousml.engine 1
adb -d logcat -s BackendApi:D
```

##### Android emulator

Use the same debug APK and URL. Reverse forwarding makes the app's `127.0.0.1` point to the Mac backend:

```bash
adb devices -l
adb -e reverse tcp:8000 tcp:8000
adb -e reverse --list
cd android
./gradlew testDebugUnitTest assembleDebug
adb -e install -r app/build/outputs/apk/debug/app-debug.apk
adb -e shell am force-stop com.autonomousml.engine
adb -e shell monkey -p com.autonomousml.engine 1
adb -e logcat -s BackendApi:D
```

With both targets connected, run the script once to configure both. Use `-d` for the physical device, `-e` for the emulator, or `-s <serial>` for an explicit target.

#### Android Studio one-click setup

Open the `android` Gradle project. A shared run configuration named **app (with backend setup)** runs the Gradle task `:app:setupAndroidDebug` before assembling and launching the debug APK. The task invokes the same script with `--start-backend`; choose the Vivo/emulator in Android Studio's device selector and click Run. After a USB disconnect, device reboot, or ADB restart, run again: the pre-launch task recreates and verifies the per-device reverse mapping.

If your Android Studio version does not import the shared run configuration, use Run → Edit Configurations → **app** → Before Launch → **+** → **Gradle-aware Make**, and set its task goal to `:app:setupAndroidDebug :app:assembleDebug`. Use this as the single Gradle-aware build step; avoid adding a second duplicate assemble task. Alternatively, run `scripts/setup_android_debug.sh --start-backend` after reconnecting and use the normal `app` configuration. The setup task is available as `./gradlew :app:setupAndroidDebug` from `android/`.

##### Local Wi-Fi override

Use the Mac's current LAN address (for example, `ipconfig getifaddr en0`; some Macs use `en1`) and ensure the phone and Mac share a network. Build with an explicit override; do not commit a machine-specific IP:

```bash
cd android
./gradlew testDebugUnitTest assembleDebug '-PAPI_BASE_URL=http://<computer-LAN-IP>:8000/'
```

##### Production

Release builds require a configured HTTPS URL and never inherit the local debug default:

```bash
cd android
./gradlew assembleRelease '-PAPI_BASE_URL=https://<deployed-api-host>/'
```

Configure normal release signing before distribution.

##### Connectivity errors

Debug Logcat (`adb -d logcat -s BackendApi:D` or `adb -e logcat -s BackendApi:D`) reports the effective base URL and sanitized request path/status without logging request bodies, passwords, or tokens. Failed sign-in can be retried; session and workspace errors also provide Retry, which performs a new backend request.

- **Timeout or refused connection on USB:** rerun `scripts/setup_android_debug.sh --start-backend`; it verifies Docker health, FastAPI and the selected device tunnel. If it fails, follow the specific failing check in its output. USB/emulator reverse mappings are lost on reconnect/restart and must be recreated.
- **ADB reports unauthorized:** unlock the device and accept the USB debugging authorization prompt, then rerun the script.
- **Backend check fails:** start the API on port 8000 and verify `curl -fsS http://127.0.0.1:8000/`.
- **Hostname unresolved:** verify the explicit `API_BASE_URL` override and network address.
- **Cleartext blocked:** use a debug build for local HTTP. Release builds intentionally require HTTPS.
- **401:** check sign-in credentials or sign in again after an expired saved session. Other HTTP errors include the backend status/detail.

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
