# Autonomous ML Engineer — Project Memory

Persistent, reusable technical knowledge for AI coding agents working on this project. Keep entries concise, verified, and specific to this codebase. Do not duplicate instructions from `AGENT.md` or current status/history from `PROGRESS.md`.

## Technical Discoveries

<!-- Add dated, verified findings that are useful across development sessions. -->

- 2026-12-03: Pandas 3.1 reads unquoted `true`/`false` as boolean (which is also numeric) and stores text columns as `StringDtype`; `pd.to_datetime(..., format="mixed", errors="coerce")` accepts ordinary integers as epoch nanoseconds. Date detection therefore requires a textual date signal (digits plus separators or month names) before parsing, not just a successful coercion.
- 2026-12-03: Recharts 3.11 is installed on the frontend; it provides responsive Bar/Pie/Scatter/Line rendering. Box plots and correlation heatmaps remain custom SVG/CSS because their statistical layout and matrix labeling are clearer without a chart abstraction.
- 2026-12-03: Preprocessing engine functions are pure (never mutate input DataFrame) and serializable, enabling safe pipeline construction, configuration saving/reloading, and reproducible preprocessing.
- 2026-12-03: All JSON responses must be NaN/Infinity-free: coerce numerics with `pd.to_numeric(errors="coerce")`, replace infinities, and use a finite-number helper before building response floats. Verified with `json.dumps(..., allow_nan=False)`.
- 2026-12-03: The frontend `VisualizationData.groups` field is used by scatter charts for string group names and by box plots for group statistics. A union type plus runtime narrowing is required; treating it as one shape causes TypeScript errors and incorrect rendering.
- 2026-12-03: Run `backend/.venv/bin/python -m pytest -q` from `backend/` and `npm run build` from `frontend/`. Current verified results: 57 passed, 1 skipped (backend); TypeScript + Vite production build passed (frontend, with a non-blocking >500 kB bundle warning).
- 2026-12-03: A chart request that is invalidated by a config/dataset/token change must also clear the frontend loading state; merely bumping a request-id ref leaves the UI stuck because the stale response's `finally` is ignored. Reset must bump the same ref so an in-flight request cannot repopulate a cleared chart.
- 2026-12-03: Line-chart summaries must distinguish source rows from aggregated points. `_line` returns the valid source-row count separately from the number of plotted points; otherwise repeated X values are misreported as missing rows.
- 2026-12-03: A package that imports locally as a PEP 420 namespace package can still be missing inside Docker. `backend/ml_engine` originally had no `__init__.py` and the Dockerfile copied only `app`/`alembic`, causing `ModuleNotFoundError: No module named 'ml_engine'` at Uvicorn startup. Keep the package markers and `COPY ml_engine ./ml_engine`; `backend/.dockerignore` excludes `.venv`, caches, tests, local data, and `.env` from the build context.
- 2026-12-13: An Alembic revision id, not just the migration filename, must match the `alembic_version.version_num` stored in PostgreSQL. A database stamped `0007_add_active_preprocessed_version` with a file declaring `0007_active_version` makes every `alembic upgrade head` fail with `Can't locate revision identified by ...`; the API container then crash-loops and the frontend reports a generic connectivity error. Check `docker compose logs api` and `select * from alembic_version` before changing frontend URLs.
- 2026-12-13: The browser should call the same-origin `/api` prefix and let Vite proxy it (`VITE_API_PROXY_TARGET=http://api:8000` in Docker, `http://localhost:8000` on the host). This avoids container `localhost`, CORS, and machine-specific IPs; `loadEnv` in `vite.config.ts` also reads process-environment `VITE_*` values passed by Compose. Auth headers and downloads must use the same base URL.
- 2026-12-13: `datasets.active_preprocessed_version_id` and `preprocessed_datasets.source_dataset_id` form a circular FK. On PostgreSQL, setting the dataset pointer in the same transaction as a new version row requires flushing the version row first (`db.add(row); db.flush()`), otherwise the dataset UPDATE violates `fk_datasets_active_preprocessed_version_id`. SQLite tests miss this because foreign-key enforcement is off by default.
- 2026-12-13: Live PostgreSQL schema can drift from ORM/migrations created in earlier sessions (`preprocessing_jobs.source_version_id` was NOT NULL and referenced `datasets.id`; `start_time` lacked its default). Prefer small idempotent corrective migrations that inspect the live schema over editing an already-applied migration; verify with `alembic current` and `alembic check`.
- 2026-12-13: Docker slim images may lack `curl`/`wget`; Compose healthchecks can use the bundled runtime instead (`python -c "import urllib.request; ..."` for the API, `node -e "fetch(...)"` for the web dev server).
- 2026-12-13: Real browser checks are possible with Playwright driving the installed Chromium-based Brave binary (`/Applications/Brave Browser.app/Contents/MacOS/Brave Browser`) when Playwright's own browsers are not downloaded. Capture `page.on("response")` for `/api/` statuses; note that a missing `/favicon.ico` produces a benign 404 console message that is not an API/CORS failure.
- 2026-12-14: Preprocessing encoding/scaling helpers return fitted `LabelEncoderMapping`/`ScalerState` objects, not JSON-safe reports. Any object written to `PreprocessingOperation.report` or a Pydantic `dict` field must pass through `_json_safe` (which calls `to_dict`, flattens NumPy arrays/scalars, and maps non-finite floats to `None`). Note `to_json_scalar` intentionally stringifies unrecognized scalars, so preserve `str`/`bool`/`int`/finite-`float` before calling it.
- 2026-12-14: `PreprocessingOperation.column` is JSON (`str` or `list[str]`) so one step can target multiple columns; migration `0012_operation_column_json` converts existing PostgreSQL values with `to_json("column")` and no-ops on SQLite. `column` is a reserved PostgreSQL keyword, so raw `ALTER TABLE` SQL must double-quote it. API validation and `PreprocessingPipeline.execute` both normalize `column` via a `_step_columns`-style helper. Verified against live PostgreSQL 17 via Docker on 2026-12-14.
- 2026-12-14: "Normalization" in the preprocessing UI is implemented as column-wise L2 normalization (divide by the fitted column norm), consistent with the per-column scaling architecture. Standard/MinMax/Robust/MaxAbs use the same fitted `ScalerState` path.
- 2026-12-14: `POST /preprocessing/sessions/{id}/apply-batch` is intentionally non-atomic per step: failed steps return `status="failed"` with an `error`, successful steps are recorded for undo/redo, a version is saved from the successful subset, and an all-fail batch leaves the session cursor/state unchanged with `version=null`.
- 2026-12-14: Single-step apply is now idempotent by `step_id`. Compute the current state from operations at/below the cursor before touching the redo buffer, return the existing operation if the same `step_id` is already in effect, and only then truncate operations beyond the cursor. This prevents duplicate history/encoded columns on retries without destroying undo/redo. Batch apply similarly skips duplicate `step_id`s within one request (`status="skipped"`).
- 2026-12-14: High-cardinality one-hot encoding is guarded twice: the UI warns above 20 unique values and requires an explicit acknowledgement, while the API returns 422 unless `parameters.allow_high_cardinality=true`. This prevents direct clients and auto-recipes from silently widening a dataset. Profiling intentionally emits no automatic one-hot recommendation for high-cardinality columns.
- 2026-12-14: API column validation cannot rely on the frontend picker: reject numerical/datetime columns for encoders, reject categorical/datetime/non-numeric columns for scaling, and treat `unique_count == row_count` with an identifier-shaped name (or non-numeric dtype) as identifier-like. Apply the same validation to the legacy `/preprocessing/encode` and `/preprocessing/scale` endpoints, not just the session pipeline.
- 2026-12-14: For profile-driven React pickers, derive selectable options from the current working profile every time it reloads: missing-value operations offer only columns with missing values, outliers/scaling only non-identifier/non-target numerical columns, encoders only categorical/boolean non-identifier/non-target columns, and every option shows a disabled reason. A single reusable checkbox/radio picker keeps behavior consistent and makes Select all/Clear selection reliable.

## Architecture and Decisions

<!-- Record significant decisions with concise reasoning and dates. -->

- 2026-12-03: Preprocessing is isolated in `backend/ml_engine/preprocessing/engine.py` (no FastAPI/DB imports) and receives a DataFrame plus a validated request. Keep JSON responses NaN/Infinity-free as above.
- 2026-12-03: Backend API endpoints follow the existing pattern of `GET /resources/{id}` and `POST /resources` with bearer auth, returning `401`, `404`, `400`, or `422` appropriately. Every endpoint scopes by token-derived user ID; cross-user IDs return 404.
- 2026-12-03: Preprocessing configurations are stored as JSON with operation name, selected columns, parameters, execution order, and fitted transformation metadata. Pipeline uses scikit-learn `Pipeline`/`ColumnTransformer` where appropriate, with fitted imputers/scalers saved alongside model artifacts.
- 2026-12-03: Never overwrite original data; store processed datasets separately with links to originals, configurations, history, parameters, and timestamps. Preprocessed datasets have `storage_key` like `"{user_id}/preprocessed/{source_dataset_id}_{version_id}.csv"`.
- 2026-12-03: Transformations fit on training data only; the same fitted transformations apply to validation and test data. Pipeline step execution order matters: imputation before encoding, scaling after encoding, type conversion as early as safe.

## Verified Solutions and Pitfalls

<!-- Record encountered problems, verified fixes, and lessons to avoid repeat mistakes. -->

- 2026-12-03: Preprocessing calculation is isolated in `backend/ml_engine/preprocessing/engine.py` (no FastAPI/DB imports) and receives a DataFrame plus a validated request. Keep JSON responses NaN/Infinity-free as described above. Verified all operations with `json.dumps(..., allow_nan=False)`.
- 2026-12-03: FastAPI parameter ordering rule: parameters without defaults must come before parameters with defaults. Dependency parameters (`CurrentUser`, `DbSession`) must be positioned carefully relative to other parameters.
- 2026-12-03: `from app.ml_engine` import fails outside Docker without `PYTHONPATH=/app`; use `from ml_engine` when running from `backend/` directory.
- 2026-12-03: Dataset ownership enforced server-side: every query scopes by token-derived user ID; cross-user IDs return 404; UUID tampering does not bypass checks.
- 2026-12-03: CSV upload validation: rejects non-CSV extensions, parser errors, empty files, and >25 MiB size limit.
- 2026-12-03: Frontend production build: `npm run build` passes (TypeScript type-check + Vite production build).
- 2026-12-03: Backend test suite: 28 passed, 1 skipped (dataset profiling, missing/duplicate/outlier analysis, basic encoding, schema validation).

## Dependencies, Configuration, and Environment

<!-- Document confirmed dependency, configuration, and environment-specific findings. -->

- 2026-12-03: The Docker image must include both `/app/app` and `/app/ml_engine`; `PYTHONPATH=/app` is set explicitly.
- 2026-12-03: Database schema is at Alembic revision `0003_preprocessed_storage_key` (current file head). `alembic check` found no model/migration differences.
- 2026-12-03: Migration files present in the repository are `0001_initial` → `0002_training_experiments_models` → `0003_preprocessed_storage_key` (current file head).
- 2026-12-03: `fastapi>=0.115,<1.0`, `uvicorn[standard]>=0.34,<1.0`, `pandas>=2.2,<4.0`, `scikit-learn>=1.5,<2.0`, `SQLAlchemy>=2.0,<3.0`, `alembic>=1.15,<2.0`, `psycopg[binary]>=3.2,<4.0`, `PyJWT>=2.10,<3.0`, `pwdlib[argon2]>=0.2,<1.0`, `pydantic-settings>=2.8,<3.0`, `email-validator>=2.2,<3.0`, `python-multipart>=0.0.20,<1.0`.

## Project Conventions

<!-- Record useful conventions not already maintained in AGENT.md. -->

- 2026-12-03: Distinguish unavailable monitoring/training/model services from successful empty account collections; their endpoints are not implemented. Dataset loading failures must remain error states, not empty results.
- 2026-12-03: Verified the shared account/data path end-to-end: React registration/upload, page reload and re-login, original CSV download for visualization, and Android emulator login/listing all used the same PostgreSQL-backed API account. A second test user received an empty list and 404 for another user's detail/file/delete requests. Restarting FastAPI left metadata and the original CSV available when PostgreSQL and `UPLOAD_DIR` remained persistent.
- 2026-12-03: Verified the `ml_engine` package needs proper `__init__.py` markers under `ml_engine`, `data`, `preprocessing`, `training`, and `evaluation` for Docker builds.
- 2026-12-03: Backward compatibility: existing visualization and dataset endpoints remain functional; preprocessing adds new endpoints without modifying existing ones.

- 2026-12-08: "UI not visible" can be a stale source/build artifact, not missing code: the working tree had a PreprocessingPage and nav edits, but the last committed frontend (`0aed650`) had no Preprocessing nav/render and the Docker web image was 5 days old. Verify the actual rendered bundle (`dist`/running container) and the committed/rendered App.tsx wiring before adding new UI. Also ensure the page has an explicit heading/section structure consistent with other pages; an unbalanced CSS brace in a media query can break Vite CSS parsing during build.

### 2026-12-08 - Processed dataset version persistence (backend+UI, verified by tests/build)
- Added authenticated preprocessing version APIs in `backend/app/api/preprocessing.py`: save/list/detail/download (`/preprocessing/versions/*`). Save validates steps/columns, executes `PreprocessingPipeline` on a copied frame, computes next `_vN` per source dataset, writes CSV atomically (`tempfile` + `os.replace`) under `settings.upload_dir/{user_id}/preprocessed/...`, stores `PreprocessedDataset` metadata (config/steps/reports/before-after counts), and rolls back DB + unlinks file on failure. Original source dataset is never modified.
- Reused existing ownership/storage helpers by adding `get_owned_preprocessed_dataset` in `backend/app/api/dataset_access.py` and using `load_dataset_frame`/`get_owned_dataset`.
- Safety fix: `PreprocessingPipeline.execute()` now raises on step failure (no silent partial-success reports) so failed saves do not persist incomplete/bad versions.
- Frontend: `PreprocessingPage.tsx` queues manual/auto-recommended steps and saves via backend; shows saved result + version history. `App.tsx` Datasets page lists/inspects/previews/selects processed versions via real API. Types/functions added in `frontend/src/api.ts`.
- Verification: `backend/.venv/bin/python -m pytest -q tests/test_preprocessing_versions.py` (4 passed), full backend `pytest -q` (34 passed, 1 skipped, 1 warning), `frontend npm run build` passed.
- Remaining: no live Docker rebuild/click-through in this session; preprocessing job lifecycle/monitoring APIs not implemented; Pipeline does not yet consume saved processed versions.

### 2026-12-09 - Undo/redo/session history + preview + restore (verified by tests/build)
- Added backend preview (`POST /preprocessing/preview`) and safe restore (`POST /preprocessing/versions/{version_id}/restore`) in `backend/app/api/preprocessing.py`; restore copies an owned processed-version CSV into a NEW `PreprocessedDataset` (incremented `_vN`, `restored_from_*` metadata), atomic write + rollback/unlink on failure. No original/existing version mutation.
- Added server-persisted preprocessing working session (`PreprocessingSession` model + migration `0005_add_preprocessing_sessions.py`) with `GET/PUT/POST reset /preprocessing/sessions/{dataset_id}`; validates step columns/ops and enforces dataset ownership.
- Frontend `PreprocessingPage.tsx`: undo/redo/clear-redo-on-new-step, reset-session (confirm), queued recipe, preview (real API, before/after + rows), session history panel, version inspect + restore/rollback (confirm) creating new version. Session state/history auto-saved to backend and reloaded per dataset.
- Verification: `pytest -q tests/test_preprocessing_sessions.py tests/test_preprocessing_undo.py tests/test_preprocessing_versions.py` => 11 passed; full backend => 41 passed, 1 skipped, 1 warning; frontend build passed.
- Limitations: recipe/session-level undo/redo (not per-step materialized intermediate dataset artifacts/cursor execution), session history stored as JSON (not normalized audit rows), no side-by-side diff UI, migrations not applied to live Postgres / no Docker click-through in this run.

### 2026-12-09 - Per-step applied undo/redo with cursor + normalized operation audit (verified)
- Replaced recipe-level undo/redo with true per-operation working-dataset model in `frontend/src/PreprocessingPage.tsx` + `backend/app/api/preprocessing.py`.
- Backend endpoints (auth + ownership validated): `POST /preprocessing/sessions/{dataset_id}/apply` (201; validates step/columns, truncates redo buffer beyond cursor, appends `PreprocessingOperation`, executes in-effect recipe over source-copy, advances cursor; failures 400/422 persist nothing), `POST .../undo` (marks latest in-effect op undone, retreats cursor), `POST .../redo` (reapplies next undone op, advances cursor), `GET .../preview` (working row/col counts, cursor, applied count, columns, preview rows), `POST .../reset` (clears operations/cursor; original & versions untouched).
- New migration `0006_add_preprocessing_operations.py`: `PreprocessingOperation` normalized audit table (operation, column, parameters, step_id, order_index, status applied|undone|reapplied, rows/cols before/after, report, executed/undone/reapplied timestamps) + `current_cursor_index` on `PreprocessingSession`. Linear alembic chain 0001→0006 verified; migration files import cleanly.
- Frontend: undo/redo toolbar disabled when empty; apply per step (manual + auto-recommended); new-op-after-undo truncates redo; reset with confirmation; refresh preview; history panel with status/timestamps/before-after counts; version inspect + restore/rollback creates NEW version.
- Verification: full backend `pytest -q` → **50 passed, 1 skipped, 1 warning** (incl. new `test_preprocessing_apply_undo_redo.py` covering single/multi apply, ordering/cursor, undo→redo, undo-then-new-op truncation, preview, reset, immutability, ownership isolation, invalid-column rejection, cursor bounds); `frontend npm run build` → passed.
- Limitations: working-dataset state computed deterministically (source + in-effect ops) rather than per-step materialized artifacts; no side-by-side visual diff table; migrations not applied to live Postgres (Postgres-targeted `DO $$` syntax); no live Docker/Playwright verification in this run.

### 2026-12-09 - Preprocessing job lifecycle APIs + System Monitoring + Pipeline integration (verified)
- Added preprocessing job lifecycle to `backend/app/api/preprocessing.py` using existing `PreprocessingJob` model (migration `0004_add_preprocessing_jobs.py` already present):
  - `POST /preprocessing/jobs` (201) — create job (queued, ownership validated)
  - `GET /preprocessing/jobs` — list owned jobs
  - `GET /preprocessing/jobs/{job_id}` — get job detail
  - `POST /preprocessing/jobs/{job_id}/cancel` — cancel queued/running job
  - `POST /preprocessing/jobs/{job_id}/retry` — retry failed/cancelled job
- Schemas: `PreprocessingJobCreate`, `PreprocessingJobRead`, `PreprocessingJobList`, `PreprocessingJobAction`
- Frontend `frontend/src/api.ts`: added `PreprocessingJobRecord`, `PreprocessingJobListResponse`, `CreatePreprocessingJobRequest` types and `createPreprocessingJob`, `getPreprocessingJobs`, `getPreprocessingJob`, `cancelPreprocessingJob`, `retryPreprocessingJob` functions
- Frontend `frontend/src/App.tsx`:
  - `MonitoringPage` now shows real preprocessing jobs (active/completed/failed/total metrics, jobs table with cancel/retry actions, refresh button)
  - `PipelinePage` dataset select now includes both original datasets and saved processed versions; selecting a version shows "Using a processed version; original source data remains unchanged." note
  - Versions state hoisted to App level (`allVersions`) and shared between DatasetPage (`onVersionsLoaded` callback) and PipelinePage
- Verification: full backend `pytest -q` → **54 passed, 1 skipped, 1 warning** (incl. new `test_preprocessing_jobs.py` covering create/list/get/cancel/retry, ownership isolation, invalid state transitions); `frontend npm run build` → passed
- Remaining: Pipeline training submission (backend training service not yet implemented), live Docker/Playwright verification, migrations applied to live Postgres

- 2026-12-14: `_quality_issues` did not report outliers. Automatic Mode requirement 1A lists outliers among detected issues, so IQR-based outlier detection was added for numerical, non-identifier, non-constant columns. Outlier issues carry `code: "outliers"`, `severity: warning`, affected columns/rows, and an empty `recommended_steps` (no single safe automatic operation exists), so the UI correctly shows "Manual review required" rather than inventing a fix.
- 2026-12-14: `issueInfo` matched `code.includes('missing')` before `code.includes('all_missing')`, so empty-column issues showed the wrong missing-values explanation. Reorder so `all_missing` is matched first with its own meaning/ML-impact/solution/data-loss text.

- 2026-12-14: Supersedes the earlier note that outlier/identifier issues have no recommended steps: outlier issues now carry a `handle_outliers` (`handling: cap`) recommendation and identifier issues carry per-column `drop_column` recommendations. Both are destructive, so the frontend deliberately does not pre-select them.
- 2026-12-14: Automatic-mode selection must not be rebuilt from scratch on `[profile]`; the working dataset is re-profiled after every apply/undo/redo, so a naive reset discards user deselections. `PreprocessingPage.tsx` now keeps a dataset-scoped `{seenKeys}` ref and reconciles: dataset change → defaults; same dataset → keep existing valid keys and add defaults only for newly seen issues. Issue identity is `code|sorted(columns)` without an array index.
- 2026-12-14: The preprocessing pipeline now supports multiple columns for `detect_outliers`, `handle_outliers`, `trim_whitespace`, and `normalize_categorical` via `_step_columns`. `remove_duplicates` accepts `parameters.subset` and validates the names. `drop_column` and `type_convert` remain single-column operations.
- 2026-12-14: Batch apply enforces idempotency by `step_id`: a step already in effect in the session, or a duplicate `step_id` inside one request, returns `status: "skipped"` and does not create an operation or version. Automatic-mode recommended steps therefore use deterministic `auto-<hash>` ids so retrying "Apply selected changes" cannot double-apply.
- 2026-12-14: A batch whose selected steps were all previously applied returns `applied_count=0`, `failed_count=0`, and `status=skipped` operations. The UI treats this as "nothing to apply", not as a failure. Issues with no `recommended_steps` render a disabled checkbox plus a manual-review explanation so every card has a selection control without pretending a no-op can run.
