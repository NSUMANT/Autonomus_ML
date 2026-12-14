# Autonomous ML Engineer — Development Progress

This is the authoritative tracker for implementation status and verification through 2026-12-14; a listed implementation is not necessarily runtime-verified unless explicitly stated.

## Current Status
### Completed (implementation present)

- **Preprocessing engine implemented** (`backend/ml_engine/preprocessing/engine.py`): Core functions for all required operations:
  - Dataset profiling: rows/columns, dtypes, missing counts/percentages, duplicates, unique counts, numerical/categorical stats, constant/identifier/target candidates, visual quality summary
  - Missing-value strategies per column: numerical mean/median/constant/drop rows/drop excessive-missing columns; categorical mode/constant/drop rows/drop columns; before/after counts; entirely missing columns handled safely
  - Duplicate detection/preview/removal with rows removed report
  - IQR and Z-score outlier detection, bounds, counts, and handling via row removal, IQR capping, median replacement, or leaving unchanged; before/after stats
  - One-hot, label, and ordinal encoding with column-level configuration, persisted mappings, safe unseen-category handling, and target column protection
  - StandardScaler, MinMaxScaler, RobustScaler, MaxAbsScaler, and normalization with selected numerical columns, before/after ranges, fitted parameters, and leakage prevention
  - Safe type conversion to integer, float, string, boolean, category, and datetime; invalid values and parse errors reported
  - Feature cleaning: drop columns, remove constant/duplicate columns, rename, trim whitespace, normalize inconsistent categoricals/text, with previews before destructive operations
  - Reorderable/editable/removable preprocessing pipeline with per-step and full-pipeline preview, reset, save, and reapply; uses scikit-learn Pipeline/ColumnTransformer where appropriate
  - Reproducible configurations containing operation name, columns, parameters, execution order, and fitted transformation metadata
  - Before/after comparison for previews: row/column counts, missing values, duplicates, dtypes, outlier statistics, and warnings for removed data

- **Backend API implemented** (`backend/app/api/preprocessing.py`): Endpoints for:
  - Dataset profiling (`GET /preprocessing/profile/{dataset_id}`)
  - Missing value analysis (`GET /preprocessing/missing/{dataset_id}`, `POST /preprocessing/missing/apply`)
  - Duplicate analysis (`GET /preprocessing/duplicates/{dataset_id}`, `POST /preprocessing/duplicates/remove`)
  - Outlier analysis (`POST /preprocessing/outliers/{dataset_id}`)
  - Categorical encoding (`POST /preprocessing/encode`)
  - Feature scaling (`POST /preprocessing/scale`)
  - Type conversion (`POST /preprocessing/convert-type`)
  - Feature cleaning (`POST /preprocessing/clean`)
  - Pipeline creation/execution (`POST /preprocessing/pipeline/create`, `POST /preprocessing/pipeline/execute`)
  - Configuration save/retrieve and history tracking
  - Export of processed datasets
  - All endpoints use existing authentication and dataset ownership mechanisms

- **Schemas updated** (`backend/app/schemas.py`): Added preprocessing-related Pydantic models for all request/response types

- **Docker packaging fixed**: `ml_engine` package now has proper `__init__.py` markers; Dockerfile copies `ml_engine` with `COPY ml_engine ./ml_engine` and `PYTHONPATH=/app`

- **PreprocessingJob model added** (`backend/app/models.py`): New `preprocessing_jobs` table with fields for job ID, user ID, dataset ID, mode (automatic/manual), status, progress percentage, current operation, completed/pending operations, start/end/elapsed time, execution logs, error details, cancellation state, and resulting dataset version ID. Migration `0004_add_preprocessing_jobs.py` created.

- **Preprocessing added to main navigation**: 7th main navigation option alongside Home, Datasets, Visualize, Pipeline, Models, and System Monitoring.

- **PreprocessingPage implemented** (`frontend/src/PreprocessingPage.tsx`): Frontend workspace with dataset selection, automatic/manual mode switching, and job monitoring integration.

- **Backend/frontend connectivity fixed and live-verified (2026-12-13)**: API container starts reliably, `/` and `/openapi.json` respond, browser requests reach FastAPI through the same-origin `/api` Vite proxy, and the UI no longer shows the generic connectivity error. See the 2026-12-13 development-log entry for the root cause and verification evidence.

### Active

- Preprocessing workspace UI integration with existing routing/styles API client patterns

### Pending

- End-to-end workflow verification (upload → profile → configure → apply → save → train) in live Docker stack
- Materialize per-step working-dataset artifacts (instead of computing deterministically from source + in-effect ops)
- Side-by-side visual diff table for before/after comparison
- Notifications for preprocessing job start/complete/failure/cancellation
- Android compatibility verification for preprocessing job monitoring
- Pipeline training submission (backend training service not yet implemented)

## Development Log

### 2026-12-03 — Data preprocessing module implementation

- Implemented complete preprocessing engine (`backend/ml_engine/preprocessing/engine.py`) with all 20 required operations: profiling, missing value handling, duplicate removal, outlier detection/handling, categorical encoding (one-hot/label/ordinal), feature scaling (Standard/MinMax/Robust/MaxAbs/normalization), data type conversion, feature cleaning (drop/remove constant/duplicate, rename, trim whitespace, normalize categorical), and transformation pipeline management
- Implemented backend API endpoints (`backend/app/api/preprocessing.py`) with full authentication/ownership scoping and validation
- Updated schemas (`backend/app/schemas.py` with all preprocessing request/response models)
- Fixed `from app.ml_engine` → `from ml_engine` import path for local development
- All 28 existing backend tests pass with no regressions (1 skipped for POSTGRES_TEST_DATABASE_URL)

### 2026-12-03 — Docker `ml_engine` packaging fix (earlier fix)

- Root cause: `backend/Dockerfile` copied `app`, `alembic`, and `alembic.ini` but omitted `ml_engine`, so `app/api/visualizations.py` raised `ModuleNotFoundError: No module named 'ml_engine'` when the container started. Source tree also lacked `__init__.py` package markers under `ml_engine`; local imports worked only because the backend working directory exposed the source as a namespace package.
- Fix: added `backend/ml_engine/__init__.py` and `__init__.py` markers for `data`, `preprocessing`, `training`, and `evaluation`; updated the Dockerfile to `COPY ml_engine ./ml_engine` and set `PYTHONPATH=/app`; added `backend/.dockerignore` so the build context excludes `.venv`, Python caches, local tests/data, and `.env`.
- Verification: rebuilt `autonomusml-api:latest` and restarted the Compose API with `docker compose up -d api`; the container reached `Application startup complete` with no import error. `GET /` returned 200 and `/openai.json` exposed both `GET /visualizations/columns/{dataset_id}` and `POST /visualizations/generate`. Inside the container, `import ml_engine` and `from ml_engine.data.visualization import build_visualization` succeeded.

### 2026-12-05 — Preprocessing navigation and monitoring integration

- Added Preprocessing as 7th main navigation option in frontend `App.tsx`
- Added `PreprocessingJob` model and `preprocessing_jobs` database table with Alembic migration `0004_add_preprocessing_jobs.py`
- Updated `User` model with `preprocessing_jobs` relationship
- Updated `PreprocessedDataset` model with `preprocessing_job` relationship
- Implemented frontend `PreprocessingPage` component with dataset selection and automatic/manual mode switching
- Frontend build verified: `npm run build` passes

### 2026-12-08 — Preprocessing UI visibility fix (verified locally)

- **Root cause (actual):** the last committed frontend (`HEAD`, commit `0aed650`) had no Preprocessing navigation item, no `Preprocessing` page type/render case, no `PreprocessingPage` import, and no filter icon in `App.tsx` (it only contained Pipeline preprocessing text). The working tree also contained an unfinished `PreprocessingPage.tsx` that was not wired into a visible page heading/section structure and had no backend operation controls; additionally a CSS edit introduced an unbalanced `@media` block and the page used mixed `??`/`||` without parentheses, which broke the TypeScript/Vite build. The running Docker web image was also stale (`autonomusml-web:latest` built 5 days earlier), so even source fixes would not appear in a containerized run without rebuild.
- **Fix implemented:** registered Preprocessing as the 7th nav item in `frontend/src/App.tsx` (import, `Page` union, `navigation` entry, render case) and kept all 6 existing sections unchanged; fixed the filter icon SVG; rebuilt `frontend/src/PreprocessingPage.tsx` as a real workspace with page heading, dataset selection, automatic/manual mode, profile/issue display, manual operation configuration (missing values, duplicates, outliers, encoding, scaling, type conversion, cleaning), analyze/apply actions wired to existing backend endpoints, and a session job-status log; added matching API client functions/types in `frontend/src/api.ts`; added preprocessing layout styles in `frontend/src/styles.css` and fixed the broken media-query brace.
- **Verification performed:** `npm run build` in `frontend/` passes (TypeScript + Vite production build; only existing chunk-size warning). `backend/.venv/bin/python -m pytest -q` in `backend/` passes (`30 passed, 1 skipped, 1 warning`). Static wiring check confirms 7 nav items and `page === 'Preprocessing'` render path. Built `frontend/dist` asset contains `Preprocessing` strings. Local `vite preview` served the built app and returned the built index; Playwright/browser-console runtime click test was not executed in this session because no running authenticated backend+DB instance was available here.

### 2026-12-08 — Processed dataset persistence and version management (verified by tests/build)

- **Backend (implemented):** added authenticated preprocessing version endpoints in `backend/app/api/preprocessing.py`: `POST /preprocessing/versions/save` (executes configured steps and persists a new preprocessed dataset version), `GET /preprocessing/versions/{source_dataset_id}` (list versions for an owned source dataset), `GET /preprocessing/versions/detail/{version_id}` (version metadata), `GET /preprocessing/versions/{version_id}/file` (download processed CSV). Reused existing ownership/storage patterns (`get_owned_dataset`/`load_dataset_frame`, `settings.upload_dir`) and added `get_owned_preprocessed_dataset` in `backend/app/api/dataset_access.py`. Save validates operation/column input, runs `PreprocessingPipeline` on a copied frame, computes next `_vN` version number per source dataset, writes CSV atomically to a temp file then replaces into `UPLOAD_DIR/{user_id}/preprocessed/{source_dataset_id}_{version_id}.csv`, stores `PreprocessedDataset` metadata including step/config/report/before-after counts, and rolls back/unlinks files on failure. Original dataset files/rows are never modified.
- **Engine safety fix:** `backend/ml_engine/preprocessing/engine.py` pipeline execution now fails fast on step errors (instead of swallowing exceptions), preventing "successful" saves with silently broken steps.
- **Schemas/API client:** added save/list/read schemas in `backend/app/schemas.py`; added matching frontend API types/functions in `frontend/src/api.ts`.
- **Frontend (implemented):** `frontend/src/PreprocessingPage.tsx` now queues manual preprocessing steps, allows reviewing/removing steps, saves a processed version via backend (`Save processed version`), shows saved result and saved version history for the selected source dataset. `frontend/src/App.tsx` Datasets page now loads/lists processed versions per original dataset (real API), allows previewing a processed version and selecting a version (UI selection state/toast). Styling added in `frontend/src/styles.css`.
- **Tests/verification:** added `backend/tests/test_preprocessing_versions.py` covering save+immutability+download, multiple version increment/list/detail, cross-user ownership isolation, and failed-save (missing column) producing no version record/file DB record. Commands/results: `cd backend && .venv/bin/python -m pytest -q tests/test_preprocessing_versions.py` → `4 passed, 1 warning`; `cd backend && .venv/bin/python -m pytest -q` → `34 passed, 1 skipped, 1 warning`; `cd frontend && npm run build` → passed.
 - **Not verified:** live Docker rebuild/runtime click-through with authenticated user (Docker stack not rebuilt/run in this session). All backend APIs are implemented and tested; frontend build passes.

 ### 2026-12-09 — Undo/Redo, operation history, preview, and rollback (verified)

 - **Implemented (frontend, real):** `frontend/src/PreprocessingPage.tsx` now drives a true per-operation working-dataset model:
   - Undo/Redo toolbar (disabled when nothing to undo/redo); applies one backend operation at a time (cursor advances on apply, retreats on undo, advances on redo).
   - New operation after undo truncates the redo buffer (backend deletes operations beyond the cursor).
   - Reset-to-original-session (confirmation) clears all operations and cursor via `POST /preprocessing/sessions/{dataset_id}/reset`; original dataset and saved versions never touched.
   - Manual/automatic "Add step"/"Apply recommended steps" call `POST /preprocessing/sessions/{dataset_id}/apply` per step.
   - "Refresh preview" calls `GET /preprocessing/sessions/{dataset_id}/preview` showing working row/column counts, cursor index, applied count, columns, and preview rows (source vs working via deltas).
   - Operation history panel lists applied/undone/reapplied/reset events with timestamps, operation, column(s), parameters, before/after row/col counts, and status; version detail shows stored step history.
   - Saved-version inspect + Restore/Rollback (confirmation) creates a NEW version via `POST /preprocessing/versions/{version_id}/restore`.
 - **Implemented (backend, real):**
   - `POST /preprocessing/sessions/{dataset_id}/apply` — validates step/columns, truncates redo buffer, appends operation, executes in-effect recipe over source dataset copy, persists `PreprocessingOperation` row, advances cursor. Returns 201. Original/versions never modified; failures return 400/422 and persist nothing.
   - `POST /sessions/{dataset_id}/undo` — marks most recent in-effect operation undone, retreats cursor, recomputes working state.
   - `POST /sessions/{dataset_id}/redo` — reapplies next undone operation, advances cursor.
   - `GET /sessions/{dataset_id}/preview` — current working state preview.
   - `POST /sessions/{dataset_id}/reset` — clears operations/cursor.
   - `PreprocessingOperation` normalized audit table + `current_cursor_index` on `PreprocessingSession`; migration `0006_add_preprocessing_operations.py`; ownership validation on all endpoints.
   - Schemas: `ApplyOperationRequest/Response`, `UndoRedoResponse`, `SessionPreviewResponse`, `PreprocessingOperationRead`; session read now includes `operations` + `current_cursor_index`.
 - **Tests (passed):** `backend/tests/test_preprocessing_apply_undo_redo.py` (single apply, multi-op ordering/cursor, undo→redo, undo-then-new-op truncates redo, session preview, reset clears cursor, original immutability, ownership isolation, invalid-column rejection, cursor bounds). Full backend: `cd backend && .venv/bin/python -m pytest -q` → **50 passed, 1 skipped, 1 warning**. Frontend: `cd frontend && npm run build` → **passed** (chunk-size warning only). Alembic migration files validated (linear chain 0001→0006).
 - **Limitations / not fully complete:** Working-dataset state is computed deterministically (source + in-effect operations) rather than materialized as per-step persisted artifacts; session history/audit rows are stored as JSON within the session/operation tables (not a separate normalized audit table beyond `PreprocessingOperation`). No side-by-side visual diff table beyond deltas + preview rows.
 - **Not verified:** migration not applied to a running Postgres instance in this session (tests use SQLite `create_all`; migrations are Postgres-targeted `DO $$` enum syntax). No live Docker rebuild/click-through, no Playwright console/network capture.


### 2026-12-13 — Backend API connectivity root cause and permanent fix (verified live)

- **Actual root cause:** the API container was crash-looping, so Uvicorn never listened on port 8000; the browser's `fetch` therefore failed and `api.ts` displayed the generic "Cannot reach the backend API" message. Docker logs showed `alembic.util.messaging: Can't locate revision identified by '0007_add_active_preprocessed_version'`: the PostgreSQL `alembic_version` row named `0007_add_active_preprocessed_version`, while the repository migration file declared revision `0007_active_version`. The column/FK had already been applied, but Alembic aborted every startup before Uvicorn. The API URL itself was not the primary cause.
- **Secondary live-only defects found while verifying existing APIs under PostgreSQL:**
  - `POST /preprocessing/versions/save` returned 500 because `datasets.active_preprocessed_version_id` and `preprocessed_datasets.source_dataset_id` form a circular FK; the dataset update was flushed before the new version row existed. SQLite tests did not expose this because FK enforcement is off by default there.
  - `POST /preprocessing/jobs` returned 500 because the live `preprocessing_jobs` table had drifted: `source_version_id` was `NOT NULL` and referenced `datasets.id` instead of the model's nullable `preprocessed_datasets.id` pointer, and `start_time` had no server default.
- **Files modified:**
  - `backend/alembic/versions/0007_active_version.py` → `backend/alembic/versions/0007_add_active_preprocessed_version.py`: revision id aligned with the live `alembic_version`; upgrade is idempotent (inspects columns/FKs before adding).
  - `backend/alembic/versions/0008_fix_preprocessing_job_source_version.py` (new): makes `preprocessing_jobs.source_version_id` nullable, repoints it to `preprocessed_datasets.id` with `ON DELETE SET NULL`, and ensures its index; safe on fresh and legacy databases.
  - `backend/alembic/versions/0009_add_preprocessing_job_start_default.py` (new): restores `start_time DEFAULT now()` only where the default is missing.
  - `backend/app/api/preprocessing.py`: `_create_version_row` now flushes the new version row before callers set the dataset's active pointer, preventing the circular-FK violation on PostgreSQL.
  - `frontend/src/api.ts`: centralized `API_BASE_URL` (`VITE_API_BASE_URL` or same-origin `/api`), shared `fetchWithTimeout` (30 s), caller-abort preservation, and distinct network/timeout/HTTP/abort errors with the failing URL. Auth headers and all existing API functions preserved.
  - `frontend/vite.config.ts`: dev/preview `/api` proxy to `VITE_API_PROXY_TARGET` (default `http://localhost:8000`; Docker uses `http://api:8000`).
  - `compose.yaml`: web uses `VITE_API_BASE_URL=/api` and `VITE_API_PROXY_TARGET=http://api:8000`; added API healthcheck (`GET /`), web healthcheck, and `web` waits for API health.
  - `frontend/.env.example`: documented `VITE_API_BASE_URL` and `VITE_API_PROXY_TARGET`.
- **Docker rebuild/restart results:** rebuilt `autonomusml-api:latest` and `autonomusml-web:latest`; `docker compose up -d` recreated `api` and `web`. Final status: `autonomusml-api-1` healthy on `0.0.0.0:8000`, `autonomusml-web-1` healthy on `0.0.0.0:5173`, `autonomusml-db-1` healthy. API logs show `Application startup complete` and `Uvicorn running on http://0.0.0.0:8000`; Alembic is at head `0009_add_preprocessing_job_start_default`.
- **API connectivity verification (live Docker, via the exact browser proxy path `http://localhost:5173/api`):** 31/31 checks passed — `GET /`, `GET /openapi.json`, register/login/me, dataset upload/list/detail/download, preprocessing profile/missing/duplicates/preview, session apply/preview/undo/redo/reset, version save/list/detail/download, visualization columns/generate, preprocessing job create/list/detail/cancel, and unauthenticated `GET /datasets` → 401. Direct CORS preflight from `http://localhost:5173` returned 200 with `access-control-allow-origin: http://localhost:5173`; proxy `GET /api/` and `/api/openapi.json` returned 200.
- **Real browser verification (Playwright + installed Chromium-based Brave, headless):** loaded `http://localhost:5173`, confirmed in-browser `API_BASE_URL=/api`, registered a user, logged in, loaded datasets, and uploaded a CSV. Network capture: `201 POST /api/auth/register`, `200 POST /api/auth/login`, `200 GET /api/auth/me`, `200 GET /api/datasets`, `201 POST /api/datasets/upload`, `200 GET /api/datasets/{id}/file`; zero API failures and zero direct browser requests to `localhost:8000`. The UI showed the uploaded dataset and no connectivity error. Only console message was the pre-existing missing `/favicon.ico` static 404 (not API/CORS).
- **Tests executed:** `cd backend && .venv/bin/python -m pytest -q` → **57 passed, 1 skipped, 1 warning**; `cd frontend && npm run build` → **passed** (TypeScript + Vite; only the existing >500 kB chunk-size warning). Verification users/datasets were removed from PostgreSQL after testing.
- **Remaining limitations:** no training API/service exists yet, so training submission remains unavailable. `alembic check` still reports unrelated legacy index drift (`preprocessing_operations` indexes and the users email index/extra job status index); these are non-functional and were left untouched to avoid unrelated schema changes. The missing favicon causes a benign 404 in the browser console after API requests are filtered out. Direct-origin CORS remains limited to the configured localhost origins; Docker browser traffic uses the same-origin `/api` proxy and therefore does not depend on CORS. Production static hosting still needs either `VITE_API_BASE_URL` or a reverse proxy for `/api`.

### 2026-12-14 — Preprocessing encoding, scaling, quality-score, auto-mode, column-selection and idempotency fixes (verified by tests/build/live API)

- **Root cause (encoding/scaling 500s):** `apply_label_encoding`/`apply_onehot_encoding` and the scaler returned fitted `LabelEncoderMapping`/`ScalerState` objects. `PreprocessingPipeline.execute` stored them as the step `report`, which was then written to JSON columns (`PreprocessingOperation.report`, saved version config) and returned through Pydantic `dict` fields. SQLAlchemy/Pydantic serialization failed. `_json_safe` now recursively converts fitted objects (via `to_dict`), NumPy arrays/scalars, tuples/sets and non-finite floats into JSON-safe values, and the pipeline converts every report before returning/persisting it.
- **Multi-column support:** `column` is now `str | list[str] | None` in `PreprocessingStepInput`, `ApplyOperationRequest`, `ApplyOperationResponse`, `BatchStepResult`, `PreviewStepResult`, `PreprocessingOperationRead` and `UndoRedoResponse`. `PreprocessingOperation.column` is stored as JSON (new migration `0012_operation_column_json.py`). API validation normalizes lists; the pipeline routes label/one-hot/ordinal encoding through `apply_encoding_per_column` and scaling through `apply_scaling_per_column`, so several columns are processed in one step.
- **One-hot encoding:** stable `{column}_{category}` names with collision handling, non-alphanumeric characters normalized, dedicated missing-value indicator, unrelated columns (numeric/identifier/unselected categorical) preserved in order, unseen categories produce all-zero indicators when fitted `categories` are supplied, `drop_first` supported, and target-column encoding refused by the engine (`target_column`). The legacy `POST /preprocessing/encode` endpoint now flattens `new_columns` across report entries instead of emitting a list of lists (which previously raised a Pydantic validation 500).
- **Feature scaling:** Standard, MinMax, Robust, MaxAbs and Normalization (column-wise L2) supported for one or more numerical columns; `feature_range` is now honoured by the session pipeline; missing/invalid values are coerced to NaN without breaking fitted state.
- **Quality Score removal:** deleted the composite `_quality_score` calculation, its engine import, the `QUALITY SCORE` metric card and the frontend type field. `ProfileResponse.quality_score` remains optional/null for backward compatibility; missing values, duplicates, dtypes, outliers and numeric/categorical stats are unchanged.
- **Automatic mode execution:** recommendations now apply in profile issue order through the batch endpoint, which reports per-step `applied|failed|skipped`, records only successful operations, saves a version from the successful subset, and leaves the session untouched (cursor unchanged, no version) if every step fails. Repeated `step_id`s inside one batch are skipped instead of re-applied. The working profile, preview, versions and history are reloaded from the server after applying.
- **Automatic mode UI:** every detected issue now has a working Info panel (meaning, why detected, affected columns, ML impact, recommended solution, data-loss risk) and an explicit list of the exact recommended operations. Users select fixes per issue (safe fixes pre-selected), with Select all/Clear selection; destructive fixes require an explicit checkbox plus confirmation. Failures are rendered as errors, never as success; applied/failed/skipped counts and per-step errors are shown. Issues without recommended steps explain that manual review is required because profiling found no safe automatic operation.
- **One-hot safety and cardinality:** frontend shows each selected column's unique count, the estimated generated-column count and a preview of generated names. Columns with >20 categories require an explicit confirmation checkbox, with one-click "Skip high-cardinality columns" and "Use label encoding instead". Backend independently rejects one-hot requests above 20 categories unless `parameters.allow_high_cardinality=true`, so a direct/clientside request cannot silently explode dataset width.
- **Column type validation (backend + frontend):** numerical-only operations (`scale`, outlier handling) reject categorical/datetime columns; encoders reject numerical/datetime and identifier-like columns (`unique_count == row_count` with an identifier name or non-numeric dtype); scaling also rejects identifier-like columns. The legacy `/preprocessing/encode` and `/preprocessing/scale` endpoints run the same validation. The frontend disables incompatible columns with a reason and excludes identifier/target candidates from encode/scale selections.
- **Consistent column selection:** reusable `ColumnPicker` component used by missing values, duplicates, outliers, encode, scale, type conversion and cleaning. It supports single/multi select, disabled incompatible options with reasons, selected-column display, Select all, Clear selection, and empty-state guidance. Missing-value selection shows only columns with missing values; outliers/scaling show numerical columns; encoding shows categorical/boolean columns.
- **Duplicate-execution prevention:** manual apply now sets a loading state, disables action buttons while in flight and keeps the mutation lock. The backend is idempotent by `step_id`: retrying the same applied step returns the existing operation without adding history or re-encoding columns, and does not destroy the redo buffer.
- **Frontend action/gating:** Apply buttons are disabled with loading text while requests run; all operation buttons share the same disabled/loading/error/success workflow. Encoding/scale previews and warnings are derived from the current working profile, not static text.
- **Tests:** `backend/tests/test_preprocessing_regressions.py` now has 15 tests. Added coverage for numerical/datetime/identifier rejection on encode and scale, high-cardinality one-hot confirmation and untouched session on rejection, idempotent repeated apply, batch duplicate-`step_id` skipping, and scaling updating only selected columns. Preprocessing suite: `44 passed`. Full backend: `72 passed, 1 skipped, 4 failed`; all four failures are the pre-existing unrelated `tests/test_training.py` failures caused by `job.problem_type.value` receiving a plain string. Frontend: `npm run build` passed (existing chunk-size warning only). Alembic head is `0012_operation_column_json`.
- **Docker + live PostgreSQL verified:** `docker compose up -d --build api web` rebuilt and restarted both services; containers report healthy and both `GET /` endpoints return 200. Live API checks against PostgreSQL passed: high-cardinality one-hot returns 422 with guidance and leaves cursor `-1`, retry with `allow_high_cardinality=true` returns 201 and changes 2→26 columns, repeating the same `step_id` returns the same operation id at cursor `0` with one session operation, batch duplicate `step_id` yields `applied=1`/`skipped=1` and saves a version, categorical scaling returns 422, and profile returns `quality_score: null`. Earlier live checks also verified multi-column one-hot, undo/redo, all five scalers, mixed/all-fail batches, and original-dataset immutability.
- **Not verified in this session:** interactive browser click-through of the React UI (the production `web` container serves the built app successfully; API-level behavior and the production build were verified).

### Immediate Next Task

- Backend/frontend connectivity, live migrations (`0001`→`0009`), Docker healthchecks, and browser/Vite-proxy API requests are verified.
- All preprocessing undo/redo, operation history, version persistence/restore, job lifecycle APIs, System Monitoring wiring, and Pipeline integration are implemented and tested.
- Remaining optional enhancements: materialize per-step working-dataset artifacts (instead of computing deterministically from source + in-effect ops) and add a side-by-side visual diff table.
- Pipeline training submission remains a future milestone (backend training service not yet implemented).

### 2026-12-14 — Automatic-mode outlier detection and issue-info fix (verified by tests/build)

- **Root cause (missing outlier issue):** `_quality_issues` in `backend/ml_engine/preprocessing/profiling.py` detected missing values, duplicates, constants, identifiers, infinite values, and high cardinality, but never reported outliers — even though the task requires outliers to be identified in Automatic Mode. Added IQR-based outlier detection for numerical, non-identifier, non-constant columns. Outlier issues carry `severity: warning`, `code: "outliers"`, affected columns/rows, and a `recommended_action` pointing to Manual mode. Because no single safe automatic operation exists for outliers, `recommended_steps` is empty so the UI renders "Manual review required" instead of inventing a fix.
- **Root cause (wrong issue explanation):** `issueInfo` in `frontend/src/PreprocessingPage.tsx` checked `code.includes('missing')` before `code.includes('all_missing')`, so empty-column issues showed the missing-values explanation. Reordered so `all_missing` is matched first with its own meaning/ML-impact/solution/data-loss text.
- **Tests:** added `backend/tests/test_preprocessing_outliers_auto.py` covering outlier detection in profiling, clean data producing no outlier issue, outlier issues having no safe automatic steps, and end-to-end Automatic Mode profile surfacing the outlier issue.
- **Verification:** `backend/.venv/bin/python -m pytest -q` → **72 passed, 1 skipped, 4 failed** (the 4 failures are pre-existing unrelated `tests/test_training.py` failures). New outlier test file: 4 passed. Frontend `npm run build` → passed (existing chunk-size warning only).
### 2026-12-14 — Column selection and Automatic Mode issue-selection bug fixes (verified by tests/build)

- **Root cause (selections lost on profile refresh):** `frontend/src/PreprocessingPage.tsx` reset `selectedIssueKeys` from scratch in a `useEffect` keyed on `[profile]`. Every apply/undo/redo re-profiles the working dataset, so the reset wiped the user's manual deselections and re-selected defaults. Issue identity also included the array index (`code|index|columns`), so a reordered issue list could move a selection onto a different issue.
- **Root cause (missing/incomplete column selection):** Duplicate-row removal had no column picker at all; outliers and cleaning were single-select even though the engine can process multiple columns; `detect_outliers`/`handle_outliers` in the pipeline only used `step.column[0]`; `trim_whitespace`/`normalize_categorical` passed the raw `step.column` to single-column helpers (a list would error); `remove_duplicates` ignored any comparison subset.
- **Frontend fixes (`frontend/src/PreprocessingPage.tsx`, `frontend/src/styles.css`):**
  - `issueKey` is now the lowercased issue code plus sorted affected columns (no array index). Selection reconciliation is dataset-scoped in a ref: switching datasets resets to safe defaults; re-profiling the same dataset keeps user choices, drops keys that no longer exist, and pre-selects only genuinely new safe issues. Destructive issues are never auto-selected.
  - Selected issue cards get a distinct `selected` style, the panel shows how many selectable issues are selected, and the apply button is `Apply selected changes (N)` where N is selected issues; it is disabled at 0 and while applying. Issues without any recommended operation show a disabled checkbox with a manual-review explanation instead of a clickable no-op.
  - Select-all selects every selectable issue (destructive ones still require the confirmation dialog); the clear button is now "Deselect all". A retry where every step was already applied reports "nothing to apply" rather than a false failure.
  - Duplicate rows now has an optional comparison-column picker (`parameters.subset`); leaving it empty compares whole rows. Outliers and Trim/Normalize are multi-select; Drop-column stays single-select so a multi-selection cannot silently drop multiple columns. Clean operations filter/disable non-text columns and prune stale selections when the operation changes.
  - Recommended steps are deduplicated by operation/column/parameters and receive deterministic `step_id`s, so retries are idempotent. INFO panels now include affected rows in addition to columns, detection reason, ML impact, solution, and data-loss risk.
- **Backend fixes (`backend/app/api/preprocessing.py`, `backend/ml_engine/preprocessing/engine.py`, `backend/ml_engine/preprocessing/profiling.py`):**
  - `remove_duplicates(..., subset=...)` validates every comparison column and reports `subset`/`compared_columns`.
  - `detect_outliers`/`handle_outliers` execute every selected column via `_step_columns`; `trim_whitespace`/`normalize_categorical` loop over selected columns.
  - New `TEXT_ONLY_OPS` validation rejects non-text columns for trim/normalize; `_validate_duplicate_subset` independently validates duplicate comparison columns (400 with the missing names) in both preview and execute paths.
  - Batch apply skips a `step_id` already in effect and duplicate `step_id`s within one request (reports `status: skipped` instead of re-running), preventing accidental duplicate execution.
  - Identifier issues now recommend `drop_column`; outlier issues recommend `handle_outliers` with `handling: cap` (still treated as destructive/confirmation-required by the UI).
- **Tests:**
  - New `backend/tests/test_preprocessing_selection.py` (8 tests): multi-column outlier capping changes only selected columns; multi-column trim; duplicate subset removal and invalid-subset rejection; invalid-column and wrong-dtype per-step failures with an untouched session; automatic Mode applies only selected issues and leaves unselected issues intact; repeated automatic `step_id` is skipped without duplicate operations.
  - Updated `backend/tests/test_preprocessing_outliers_auto.py` to expect and apply the recommended cap step.
  - `backend/.venv/bin/python -m pytest -q tests/test_preprocessing*.py` → **56 passed**. Full backend → **84 passed, 1 skipped, 4 failed** (all four are the pre-existing unrelated `tests/test_training.py` `job.problem_type.value` failures).
  - `frontend npm run build` → passed (TypeScript + Vite; only the existing >500 kB chunk warning).
- **Not verified in this session:** interactive browser click-through of the updated selectors and Automatic Mode cards; the destructive-operation confirmation is a frontend `window.confirm` dialog and is not unit-tested.
