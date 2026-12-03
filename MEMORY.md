# Autonomous ML Engineer — Project Memory

Persistent, reusable technical knowledge for AI coding agents working on this project. Keep entries concise, verified, and specific to this codebase. Do not duplicate instructions from `AGENT.md` or current status/history from `PROGRESS.md`.

## Technical Discoveries

<!-- Add dated, verified findings that are useful across development sessions. -->

- 2026-12-03: Pandas 3.1 reads unquoted `true`/`false` as boolean (which is also numeric) and stores text columns as `StringDtype`; `pd.to_datetime(..., format="mixed", errors="coerce")` accepts ordinary integers as epoch nanoseconds. Date detection therefore requires a textual date signal (digits plus separators or month names) before parsing, not just a successful coercion.
- 2026-12-03: Recharts 3.11 is installed on the frontend; it provides responsive Bar/Pie/Scatter/Line rendering. Box plots and correlation heatmaps remain custom SVG/CSS because their statistical layout and matrix labeling are clearer without a chart abstraction.

## Architecture and Decisions

<!-- Record significant decisions with concise reasoning and dates. -->

## Verified Solutions and Pitfalls

<!-- Record encountered problems, verified fixes, and lessons to avoid repeat mistakes. -->

- 2026-12-03: Visualization calculation is isolated in `backend/ml_engine/data/visualization.py` (no FastAPI/DB imports) and receives a DataFrame plus a validated request. Keep JSON responses NaN/Infinity-free: coerce numerics with `pd.to_numeric(errors="coerce")`, replace infinities, and use a finite-number helper before building response floats. Verified all seven chart types with `json.dumps(..., allow_nan=False)`.
- 2026-12-03: The frontend `VisualizationData.groups` field is used by scatter charts for string group names and by box plots for group statistics. A union type plus runtime narrowing is required; treating it as one shape causes TypeScript errors and incorrect rendering.
- 2026-12-03: Run `backend/.venv/bin/python -m pytest -q` from `backend/` and `npm run build` from `frontend/`. Current verified results: 28 passed, 1 skipped (backend); TypeScript + Vite production build passed (frontend, with a non-blocking >500 kB bundle warning).
- 2026-12-03: A chart request that is invalidated by a config/dataset/token change must also clear the frontend loading state; merely bumping a request-id ref leaves the UI stuck because the stale response's `finally` is ignored. Reset must bump the same ref so an in-flight request cannot repopulate a cleared chart.
- 2026-12-03: Line-chart summaries must distinguish source rows from aggregated points. `_line` returns the valid source-row count separately from the number of plotted points; otherwise repeated X values are misreported as missing rows.
- 2026-12-03: A package that imports locally as a PEP 420 namespace package can still be missing inside Docker. `backend/ml_engine` originally had no `__init__.py` and the Dockerfile copied only `app`/`alembic`, causing `ModuleNotFoundError: No module named 'ml_engine'` at Uvicorn startup. Keep the package markers and `COPY ml_engine ./ml_engine`; `backend/.dockerignore` excludes `.venv`, caches, tests, local data, and `.env` from the build context.

## Implementation Details and API Contracts

<!-- Capture non-obvious behavior, interfaces, and integration requirements. -->

- 2026-11-29: Shared backend contracts are `POST /auth/register` (`username`, `email`, `password`), `POST /auth/login` (`email`, `password`, returns `access_token`, `token_type`, public `user`), `GET /auth/me`, multipart `POST /datasets/upload` (`file`), `GET /datasets` (`{items,count}` metadata only), `GET /datasets/{dataset_id}`, `GET /datasets/{dataset_id}/file` (original CSV bytes), and `DELETE /datasets/{dataset_id}`. Protected APIs use `Authorization: Bearer <JWT>`; every dataset query scopes by token-derived user ID and cross-user IDs return 404.
- 2026-11-29: Dataset metadata contains `id`, `name`, `original_filename`, `file_size`, `row_count`, `column_count`, `columns` (`[{name,data_type}]`), and `created_at`. Storage keys and filesystem paths are server-internal. The list endpoint never reads or returns CSV rows; React downloads the original only when preview/visualization needs contents.
- 2026-12-03: Visualization contracts are `GET /visualizations/columns/{dataset_id}` and `POST /visualizations/generate`. The columns response is `{dataset_id,dataset_name,row_count,column_count,columns:[{name,dtype,semantic_type,unique_count,missing_count,sample_values,categorical_allowed}],warnings}`, where `semantic_type` is `numerical|categorical|boolean|datetime|other`. The generate request is `{dataset_id,chart_type,x_column?,y_column?,group_column?,columns?,aggregation?,sort?,bins?,opacity?,point_size?,correlation?}` and rejects unknown fields; the response is `{chart_type,title,data,summary:{rows_total,rows_used,missing_values_skipped,truncated,warnings}}`. Both endpoints require a bearer token, return 404 for missing/other-user datasets, and never include storage paths.
- 2026-12-03: Visualization limits are 12 displayed categories (count/sum combine the remainder into `Other`; mean/min/max omit them with a warning), 12 scatter groups (the least frequent are combined into `Other`), 5,000 scatter/line points (deterministic stride/preview), 8 heatmap columns, and 100 capped outliers per box group. Pie values must be non-negative and total above zero. Box whiskers are 1.5 × IQR. Correlations are pairwise-complete Pearson or Spearman; constant and all-missing columns produce `null` cells with distinct warnings.

## Dependencies, Configuration, and Environment

<!-- Document confirmed dependency, configuration, and environment-specific findings. -->

- 2026-11-28: The Android app builds with Gradle wrapper 9.5.0, Android Gradle Plugin 9.0.0, Kotlin 2.2.10 Compose compiler plugin, and the SDK installed at `$HOME/Library/Android/sdk`. Supply `ANDROID_HOME`, `ANDROID_SDK_ROOT`, and Android Studio's bundled JBR `JAVA_HOME` when building in this environment; no system `gradle` command is installed.
- 2026-11-28: Installed SDK platform reports API 37.0; AGP 9.0.0 warns it was tested through 36.1, though `assembleDebug` and local unit tests passed with 37.0.
- 2026-11-29: Local PostgreSQL is available at `localhost:5432`; development DB `autonomous_ml` was migrated and exercised by API integration tests. A fresh temporary DB was also migrated and passed `alembic check`.
- 2026-12-03: Docker 29.9.3 and Docker Compose 5.7.1 are available. The API image builds from `backend/`, starts with `docker compose up -d api`, and has been verified with real auth/upload/visualization requests. The image must include both `/app/app` and `/app/ml_engine`; `PYTHONPATH=/app` is set explicitly.
- 2026-11-29: Database schema is at Alembic revision `0002_email_index`; `alembic check` found no model/migration differences. The unit + PostgreSQL process-restart suite passes against the local `autonomous_ml` database.
- 2026-12-03: Migration files present in the repository are `0001_initial` → `0002_training_experiments_models` → `0003_preprocessed_storage_key` (current file head). The older `0002_email_index` note above no longer matches the repository; migration/DB state was not re-run during the visualization work, so verify with `alembic current`/`alembic check` before relying on it.

## Architecture and Decisions

- 2026-11-28: Android UI uses Jetpack Compose with Material 3 rather than XML layouts. The first milestone keeps authentication state in a ViewModel exposed as StateFlow; the temporary demo auth does not persist accounts or credentials and is not connected to FastAPI.
- 2026-11-29: Web and Android access tokens are memory-only, not localStorage/plain preferences. Users sign in again after a full client restart; database-owned datasets remain and are reloaded after login. Android's debug API base defaults to `http://10.0.2.2:8000/`, is overridable with `-PAPI_BASE_URL=...`, and permits cleartext only in the debug manifest.

## Project Conventions

<!-- Record useful conventions not already maintained in AGENT.md. -->

- 2026-11-29: Distinguish unavailable monitoring/training/model services from successful empty account collections; their endpoints are not implemented. Dataset loading failures must remain error states, not empty results. React uses `/datasets/{id}/file` to repopulate rows after a later login without fetching file contents in the list request.
- 2026-11-29: Verified the shared account/data path end-to-end: React registration/upload, page reload and re-login, original CSV download for visualization, and Android emulator login/listing all used the same PostgreSQL-backed API account. A second test user received an empty list and 404 for another user's detail/file/delete requests. Restarting FastAPI left metadata and the original CSV available when PostgreSQL and `UPLOAD_DIR` remained persistent.
- 2026-12-02: Backend test suite expanded with 4 new tests verifying cross-user isolation and JWT expiration:
  - `test_unknown_email_rejection`: Verifies login with never-registered email returns 401
  - `test_expired_jwt_rejection`: Verifies JWT `exp` claim enforcement via direct `jwt.decode`/`jwt.encode`
  - `test_cross_user_dataset_download_rejection`: Verifies User B gets 404 downloading User A's dataset file
  - `test_cross_user_dataset_delete_rejection`: Verifies User B gets 404 deleting User A's dataset
- Confirmed password hashing uses Argon2 via `pwdlib.recommended()`; hashes start with `$argon2id$`.
- JWT tokens use HS256 algorithm with `jwt_secret_key` (≥32 chars); access token expiry configured via `JWT_ACCESS_TOKEN_MINUTES` (default 30).
- Dataset ownership enforced server-side: every query scopes by token-derived user ID; cross-user IDs return 404; UUID tampering does not bypass checks.
- CSV upload validation: rejects non-CSV extensions, parser errors, empty files, and >25 MiB size limit.
- Frontend production build: `npm run build` passes (TypeScript type-check + Vite production build).
- Android unit test architecture verified; debug build constrained by JDK/jlink environment (known AGP 9.0.0 / API 37 compatibility warning).
