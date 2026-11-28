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

## Dependencies, Configuration, and Environment

<!-- Document confirmed dependency, configuration, and environment-specific findings. -->

- 2026-11-28: The Android app builds with Gradle wrapper 9.5.0, Android Gradle Plugin 9.0.0, Kotlin 2.2.10 Compose compiler plugin, and the SDK installed at `$HOME/Library/Android/sdk`. Supply `ANDROID_HOME`, `ANDROID_SDK_ROOT`, and Android Studio's bundled JBR `JAVA_HOME` when building in this environment; no system `gradle` command is installed.
- 2026-11-28: Installed SDK platform reports API 37.0; AGP 9.0.0 warns it was tested through 36.1, though `assembleDebug` and local unit tests passed with 37.0.

## Architecture and Decisions

- 2026-11-28: Android UI uses Jetpack Compose with Material 3 rather than XML layouts. The first milestone keeps authentication state in a ViewModel exposed as StateFlow; the temporary demo auth does not persist accounts or credentials and is not connected to FastAPI.

## Project Conventions

<!-- Record useful conventions not already maintained in AGENT.md. -->
