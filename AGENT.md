
# Autonomous ML Engineer
## Project Agent Instructions

> Project knowledge is maintained across three files: `AGENT.md` contains instructions and project rules, `PROGRESS.md` contains current implementation status and development history, and `MEMORY.md` contains accumulated technical knowledge and discoveries.
> Keep each file focused on its purpose and update it when relevant information changes.

---

# 1. Project Vision

Build an **Autonomous ML Engineer**, a shared MLOps platform consisting of a web application, an Android application, and one shared backend and database. Both applications use the same authentication system, user-owned datasets, training jobs, experiments, saved models, model versions, and monitoring information. A user can sign in to both applications with the same email and password; changes made in either client are reflected in the other through the shared backend.

The platform supports dataset management and visualization, configurable initial training, model comparison and explicit model saving, experiment history, operational monitoring, and retraining. Automation should be useful and explainable; do not imply that the platform acts autonomously where a user decision is required.

---

# 2. Product Architecture

The product has three clients/services: a web application, an Android application, and a shared backend with a shared database. Both applications authenticate against the same backend and access the same user-owned records. Neither client keeps an independent copy of datasets, models, jobs, experiments, or monitoring state.

## A. Web Application — Primary Workspace

Technology: React + TypeScript.

Users can register with username, email, and password, and sign in with email and password. The main sections and their boundaries are:

- **Home:** overview of the user's workspace, including relevant dataset and saved-model information, training activity, and system status; provide clear shortcuts to the other sections.
- **Datasets:** upload, list, inspect, preview, version, and delete the current user's datasets. Show row and column counts, data types, and available preprocessed versions. Original files are immutable. Preprocessing creates a separate version that is also listed in Datasets (for example, `Customers.csv` and `Customers_preprocessed_v1.csv`).
- **Visualize:** independently select one of the user's datasets, inspect its columns, choose features and a chart type, configure the chart, and display it. Support Bar, Pie, Histogram, Scatter, Line, Box, and Heatmap charts with options appropriate to the chart (for example, axes, category/value, numerical feature, or selected numerical columns). Visualization does not require model training. History is optional; users can create a visualization without saving it.
- **Pipeline:** configure and start initial ML training only: select one dataset, choose whether to preprocess, choose classification or regression, select one or more suitable algorithms, review the configuration, and start training. Show initial candidate comparison and candidate selection/save actions in Pipeline results.
- **Models:** the user's personal collection of candidates they explicitly saved. Show details including algorithm, source dataset, preprocessing configuration, training parameters, evaluation metrics, artifacts, versions, and deployment information if supported. Unsaved candidates are not saved models.
- **System Monitoring:** operational view of training jobs, progress, notifications, model performance, drift and other alerts, activity history, and retraining of existing saved models. Show retrained candidate comparisons here and let users save selected candidates as new model versions.

Experiments are automatically created records for training executions, not a main navigation section or separate user-configured workflow. They may be surfaced through training history or monitoring interfaces.

## B. Shared Backend + Autonomous ML Engine — Core Services

Technology: Python + FastAPI.

Responsibilities include:

- Register users with username, email, and password; authenticate with email and password; enforce authorization and ownership for every user-owned resource.
- Associate datasets, visualizations when persisted, jobs, experiments, models, and monitoring records with `user_id`; never expose another user's resources.
- Expose REST APIs and validate user configurations.
- Manage datasets and immutable original/preprocessed versions.
- Process visualization requests independently from training.
- Orchestrate initial training and operational retraining jobs.
- Execute leakage-safe preprocessing and training, evaluate selected candidates, and persist experiment records and model artifacts.
- Save a candidate into the user's Models collection only after explicit user selection; preserve prior model versions.
- Provide job status, monitoring, drift detection, activity, and notification information to both clients.

Initial ML libraries:

- Pandas
- NumPy
- Scikit-learn
- XGBoost
- PyTorch (when required)

MLOps technologies:

- MLflow — experiment tracking and model management.
- Evidently — data and model monitoring.
- PostgreSQL — application metadata and persistent records.
- Docker — reproducible environments and deployment.

## C. Android Companion Application

Technology: Kotlin + Jetpack Compose. Compose is used for native Android UI; keep shared application state in ViewModels and expose it with StateFlow.

Android is a lightweight companion for saved model management, schema-driven prediction, retraining, training activity, and lifecycle notifications. It does not configure initial training, manage datasets/preprocessing, compare candidates, or perform drift analytics. Those development and management workflows remain in the web application. Android uses the same backend, authentication, database, and user-owned resources.

Responsibilities:

- Sign in using the same email and password as the web application.
- Use four primary destinations: Home, Models, Training, and Notifications; retain account settings and authentication.
- View backend-derived saved model counts, active/completed/failed training, job progress/history, and lifecycle notifications.
- Run prediction through the saved model's backend-provided feature schema; submit retraining using saved source/configuration defaults.
- Do not duplicate dataset management, preprocessing, initial pipeline configuration, candidate comparison, drift analytics, or inference logic on Android.
- Keep every action synchronized with the web application through the shared backend. Android lifecycle notifications are in-app backend events; do not claim closed-app delivery unless verified push infrastructure is added.
- Route all Android API traffic through the shared `BackendConnectionManager`/Retrofit transport. Every debug build uses the fixed `http://127.0.0.1:8000/` URL and per-serial ADB reverse mappings for both emulators and physical devices. There is no LAN mode or fallback. Release builds use only the configured HTTPS backend. Verify `/health/ready` service identity, API version, and database readiness before sending authenticated requests. Host-side ADB tooling stays outside the app; never let the app execute host commands.

---

# 3. High-Level System Workflow

```text
Web application ──┐
                  ├── Shared REST API / authentication ── Shared services + PostgreSQL
Android app ──────┘                                      ├── user-owned datasets/versions
                                                         ├── visualization processing
                                                         ├── initial training + experiments
                                                         ├── explicitly saved models/versions
                                                         └── monitoring/retraining/notifications
```

Initial training: Pipeline selection and configuration → optional leakage-safe preprocessing → selected algorithms train → candidate metrics are compared in Pipeline results → user selects candidate(s) to save → selected candidate(s) become saved Models. Each training execution creates an experiment record associated with the user and job. Unselected results remain in training/experiment history according to the retention policy.

Visualization: user selects an owned dataset and chart configuration → backend processes and returns the visualization without requiring a training run.

Retraining: System Monitoring selects an existing saved model → a new job trains suitable candidates → candidates are compared in System Monitoring → the user selects candidates to save as new versions. Existing model versions are never overwritten. Web and Android clients observe the same records and state.

---

# 4. Initial Training and Model Lifecycle

Pipeline is limited to the initial training workflow:

1. Select one dataset owned by the logged-in user.
2. Choose **Yes** or **No** for optional preprocessing.
3. Select Classification or Regression.
4. Select one or more suitable algorithms.
5. Review the configuration and start training.
6. Create a training job and its experiment record automatically.
7. Train only the selected algorithms, evaluate candidates, and compare their results in Pipeline.
8. Let the user explicitly choose one or more candidates to save. Only selected candidates enter Models; unselected results remain in training/experiment history under the retention policy.

For classification, support suitable metrics such as Accuracy, Precision, Recall, F1-score, and Confusion Matrix. For regression, support MAE, MSE, RMSE, and R². The metrics and algorithms offered must match the problem type.

Initial candidate algorithms:

Classification:
- Logistic Regression.
- Decision Tree.
- Random Forest.
- XGBoost.

Regression:
- Linear Regression.
- Decision Tree Regressor.
- Random Forest Regressor.
- XGBoost Regressor.

Additional algorithms such as Support Vector Machines may be offered only when they are implemented and suitable for the selected problem.

If preprocessing is enabled, apply the configured operations, preserve the source, and create/store a distinct preprocessed dataset version in Datasets. Fit every transformation using training data only, use the fitted transformation in that candidate's training/inference pipeline, and save it with the model artifacts. If optional preprocessing is disabled, use the original dataset with only the validation and safe preparation necessary to train. Never overwrite an original or existing preprocessed dataset version.

Experiments are execution records, not saved models. Record user, job, selected dataset, preprocessing choice/configuration, algorithms, training parameters, results, and execution status. Pipeline never manages saved model collections/versions, deployments, operational monitoring, or retraining.

System Monitoring owns operational job visibility and retraining. Retraining starts from an existing saved model, creates a new job, compares retrained candidates in System Monitoring, and saves selected candidates as new model versions without replacing prior versions.

Visualization is a separate dataset workflow and can run without an ML training job.

---

# 5. Technology Stack

| Component | Technology |
|---|---|
| Web frontend | React + TypeScript |
| Backend | Python + FastAPI |
| Mobile | Kotlin + Jetpack Compose |
| Data processing | Pandas + NumPy |
| Machine Learning | Scikit-learn |
| Advanced ML | XGBoost + PyTorch |
| Experiment tracking | MLflow |
| Drift monitoring | Evidently |
| Database | PostgreSQL |
| API communication | REST |
| Containerization | Docker |
| Version control | Git + GitHub |

Technology choices can be revised when implementation requires it.

Do not introduce unnecessary technologies.

---

# 6. Repository Structure

Current project structure:

AutonomousML/
│
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── core/
│   │   ├── schemas/
│   │   └── main.py
│   │
│   ├── ml_engine/
│   │   ├── data/
│   │   ├── preprocessing/
│   │   ├── training/
│   │   └── evaluation/
│   │
│   └── requirements.txt
│
├── frontend/
│
├── android/
│
├── docker/
│
├── tests/
│
├── docs/
│
├── AGENT.md
├── PROGRESS.md
├── MEMORY.md
│
└── README.md

Additional directories and files should be introduced when needed.

Do not create unnecessary files or folders prematurely.

---

# 7. Development Roadmap

This section describes planned project scope, not implementation status. `PROGRESS.md` is the only development progress tracker; do not maintain completion checkboxes, task status, or a current next-step list here.

## Phase 1 — Backend Foundation

- Set up Python virtual environment and reproducible dependencies; verify the existing FastAPI application and endpoints.
- Establish registration/login, authorization, `user_id` ownership, API schemas, error handling, and persistence foundations for the shared web/Android backend.

## Phase 2 — Autonomous ML Engine

- Implement user-scoped dataset upload, validation, profiling, deletion, and immutable original/preprocessed versions.
- Implement visualization processing independently of training.
- Implement the Pipeline-only initial training flow, leakage-safe preprocessing, selected-algorithm training, evaluation/comparison, automatic experiment records, and explicit candidate saving into versioned Models.

## Phase 3 — Experiment Tracking

- Integrate MLflow for automatic experiment records, model artifacts, and training history. Experiments are not a separate main navigation module.

## Phase 4 — Web Dashboard

- Build the React + TypeScript Home, Datasets, Visualize, Pipeline, Models, and System Monitoring sections, preserving clear responsibility boundaries and integrating shared backend APIs.

## Phase 5 — Monitoring and Automation

- Integrate Evidently and implement operational job/performance/drift monitoring, notifications, activity history, and retraining with candidate comparison and explicit new-version saving in System Monitoring.

## Phase 6 — Android Companion

- Build the Kotlin + Jetpack Compose Android companion using the shared backend/authentication for mobile monitoring, notifications, retraining, candidate comparison, and model-version saving.

## Phase 7 — Deployment

- Dockerize and deploy the backend, frontend, PostgreSQL, and MLflow; document production configuration.

---

# 8. Development Principles

1. Build real functionality, not just UI mockups; clearly label UI demonstration data when a backend capability is not yet available.
2. Develop incrementally.
3. Verify every implementation milestone.
4. Do not mark unfinished work as completed.
5. Keep backend APIs modular.
6. Separate application logic from ML logic.
7. Write reusable and testable code.
8. Handle errors and edge cases.
9. Prevent data leakage during model training.
10. Enforce user ownership and authorization for every user-owned resource.
11. Preserve original datasets and saved model versions; create new versions instead of overwriting.
12. Keep Pipeline initial-training responsibilities separate from System Monitoring operations and retraining.
13. Save trained candidates only after explicit user selection.
14. Prefer explainable automation over exaggerated claims of autonomy.
15. Avoid unnecessary complexity.
16. Document important architecture decisions.

### Frontend design and assets

- The web workspace follows the Android editorial theme: `#F5F5F3` background, `#FAFAF8` surfaces, `#171717` ink, `#626262` secondary text, and `#DFDFDF` borders. Use Cormorant Garamond for editorial headings, Inter for interface text, and IBM Plex Mono for technical labels and metrics.
- Reuse the generated orbital sphere variants through `frontend/src/BrandLogo.tsx`; retain the official proportions and black/white artwork. Keep web brand assets and font files in `frontend/public/` with the supplied font licence notices. `frontend/Dockerfile` must copy `public/` into the image.
- Keep new web presentation tokens and component rules in `frontend/src/editorial.css`; use component-scoped selectors and keep legacy `styles.css` for the existing workflow-specific rules. Sidebar hover and active states are monochrome. Auth inputs use one wrapper border and borderless inner inputs.

The system should gradually evolve from an automated ML pipeline into a more autonomous ML engineering platform.

---

# 9. Agent Instructions and Progress Workflow

You are assisting with the development of Autonomous ML Engineer.

Before making changes:

1. Read `AGENT.md` and `PROGRESS.md` at the beginning of every development session; also read `MEMORY.md` for accumulated technical knowledge.
2. Inspect the actual project directory and relevant source files.
3. Compare documented progress against the implementation; understand what is actually present and avoid duplicating it.
4. Never treat a document's completed label as proof that a feature exists or works.
5. If `PROGRESS.md` is missing, inspect the codebase first and create the tracker from verified findings rather than assuming no work has been done.

During development:

- Explain important implementation decisions.
- Follow modular architecture.
- Write maintainable code.
- Avoid unnecessary abstractions.
- Add tests for important functionality.
- Do not modify unrelated files.
- Do not assume a command or operation succeeded without verification.

After completing a task:

1. Verify the implementation.
2. After every meaningful implementation milestone, update `PROGRESS.md`: update completed, ongoing, pending, bug, implementation-detail, and milestone information as relevant; mark work complete only after verification.
3. Record the milestone date, files created or modified, relevant decisions/bugs/fixes, and the immediate next task. Keep the development log chronological and retain historical records.
4. Add genuinely useful, reusable technical discoveries to `MEMORY.md` as they are verified; do not defer useful updates until the end of a project.
5. Update `AGENT.md` only when project vision, architecture, technology choices, instructions, or major decisions change. Do not use it as the primary progress tracker or duplicate the full roadmap/status there.
6. Keep `AGENT.md` and `PROGRESS.md` consistent; avoid temporary conversation details and duplication between these files.
7. Keep all documentation consistent with the actual repository and never fabricate implementation progress.

Never claim a feature is implemented unless it has been verified.

Use each documentation file for its defined purpose: `AGENT.md` for project context, architecture, technology stack, conventions, and instructions; `PROGRESS.md` for implementation status, bugs, milestones, dated development history, changed-file records, and the immediate next task; and `MEMORY.md` for accumulated technical knowledge and discoveries.
