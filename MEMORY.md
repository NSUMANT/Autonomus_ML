# Autonomous ML Engineer — Project Memory

Persistent, reusable technical knowledge for AI coding agents working on this project. Keep entries concise, verified, and specific to this codebase. Do not duplicate instructions from `AGENT.md` or current status/history from `PROGRESS.md`.

## Technical Discoveries

<!-- Add dated, verified findings that are useful across development sessions. -->

## Architecture and Decisions

<!-- Record significant decisions with concise reasoning and dates. -->

## Verified Solutions and Pitfalls

<!-- Record encountered problems, verified fixes, and lessons to avoid repeat mistakes. -->

## Implementation Details and API Contracts

<!-- Capture non-obvious behavior, interfaces, and integration requirements. -->

- 2026-11-29: Shared backend contracts are `POST /auth/register` (`username`, `email`, `password`), `POST /auth/login` (`email`, `password`, returns `access_token`, `token_type`, public `user`), `GET /auth/me`, multipart `POST /datasets/upload` (`file`), `GET /datasets` (`{items,count}` metadata only), `GET /datasets/{dataset_id}`, `GET /datasets/{dataset_id}/file` (original CSV bytes), and `DELETE /datasets/{dataset_id}`. Protected APIs use `Authorization: Bearer <JWT>`; every dataset query scopes by token-derived user ID and cross-user IDs return 404.
- 2026-11-29: Dataset metadata contains `id`, `name`, `original_filename`, `file_size`, `row_count`, `column_count`, `columns` (`[{name,data_type}]`), and `created_at`. Storage keys and filesystem paths are server-internal. The list endpoint never reads or returns CSV rows; React downloads the original only when preview/visualization needs contents.

## Dependencies, Configuration, and Environment

<!-- Document confirmed dependency, configuration, and environment-specific findings. -->

- 2026-11-28: The Android app builds with Gradle wrapper 9.5.0, Android Gradle Plugin 9.0.0, Kotlin 2.2.10 Compose compiler plugin, and the SDK installed at `$HOME/Library/Android/sdk`. Supply `ANDROID_HOME`, `ANDROID_SDK_ROOT`, and Android Studio's bundled JBR `JAVA_HOME` when building in this environment; no system `gradle` command is installed.
- 2026-11-28: Installed SDK platform reports API 37.0; AGP 9.0.0 warns it was tested through 36.1, though `assembleDebug` and local unit tests passed with 37.0.
- 2026-11-29: Local PostgreSQL is available at `localhost:5432`; development DB `autonomous_ml` was migrated and exercised by API integration tests. A fresh temporary DB was also migrated and passed `alembic check`. Docker is not installed, so `compose.yaml` is present and YAML-parsed but container behavior/volumes remain unverified.
- 2026-11-29: Database schema is at Alembic revision `0002_email_index`; `alembic check` found no model/migration differences. The unit + PostgreSQL process-restart suite passes against the local `autonomous_ml` database.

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
