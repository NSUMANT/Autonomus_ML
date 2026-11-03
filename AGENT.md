
# Autonomous ML Engineer
## Project Agent Instructions

> Project knowledge is maintained across three files: `AGENT.md` contains instructions and project rules, `PROGRESS.md` contains current implementation status and development history, and `MEMORY.md` contains accumulated technical knowledge and discoveries.
> Keep each file focused on its purpose and update it when relevant information changes.

---

# 1. Project Vision

Build an **Autonomous ML Engineer**, an intelligent MLOps platform that automates the machine learning lifecycle.

The platform should independently perform tasks such as:

- Dataset analysis and validation.
- Automated data preprocessing.
- Feature engineering.
- Algorithm selection.
- Model training and hyperparameter optimization.
- Model evaluation and comparison.
- Experiment tracking.
- Model deployment support.
- Data drift and model performance monitoring.
- Automated retraining workflows.

The objective is to build a realistic, end-to-end autonomous ML platform suitable for a professional software engineering and data science portfolio.

This is not simply an application that trains ML models. The core value is intelligent automation of ML engineering workflows.

---

# 2. Product Architecture

The agreed architecture consists of three major components.

## A. Web Dashboard — Primary Interface

Technology: React + TypeScript (initial choice).

Responsibilities:

- Upload and manage datasets.
- Inspect dataset information and statistical profiles.
- Configure ML pipelines.
- Start and monitor training jobs.
- View preprocessing reports.
- Compare different ML models.
- Visualize evaluation metrics.
- Inspect experiment history.
- Manage model versions.
- View monitoring and drift reports.
- Approve automated retraining when required.

The web dashboard is the primary workspace for ML engineers.

## B. Backend + Autonomous ML Engine — Core Intelligence

Technology: Python + FastAPI.

Responsibilities:

- Expose REST APIs.
- Manage datasets and pipeline requests.
- Validate user configurations.
- Orchestrate ML workflows.
- Execute preprocessing.
- Select suitable algorithms.
- Train candidate models.
- Evaluate and rank models.
- Track experiments.
- Store model artifacts.
- Monitor model performance.
- Detect data drift.
- Trigger retraining workflows.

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

Technology: Kotlin + XML.

The Android application is NOT the primary ML workspace.

Its purpose is to provide remote monitoring and control.

Responsibilities:

- Monitor ML pipeline status.
- Receive notifications about failed jobs.
- Receive data drift alerts.
- View model performance summaries.
- Review monitoring reports.
- Approve or trigger retraining workflows.

Example:

1. An ML model experiences performance degradation.
2. The monitoring system detects the issue.
3. The Android application receives an alert.
4. The engineer reviews the issue.
5. The engineer approves retraining.
6. The backend executes the retraining workflow.

---

# 3. High-Level System Workflow

Web Dashboard
      |
      | REST API
      |
FastAPI Backend
      |
      v
Pipeline Orchestrator
      |
      v
Autonomous ML Engine
      |
      +---- Data Validation
      |
      +---- Data Profiling
      |
      +---- Preprocessing
      |
      +---- Feature Engineering
      |
      +---- Model Selection
      |
      +---- Model Training
      |
      +---- Model Evaluation
      |
      +---- Best Model Selection
      |
      v
MLflow + PostgreSQL
      |
      v
Web Dashboard Results

Monitoring System
      |
      v
Drift Detection
      |
      v
Android Notifications
      |
      v
Human Approval / Retraining

---

# 4. First MVP — End-to-End ML Pipeline

The first milestone is to implement one complete working tabular ML pipeline.

Workflow:

1. User uploads a CSV dataset.
2. System validates the dataset.
3. System identifies:
   - Missing values.
   - Duplicate records.
   - Data types.
   - Numerical and categorical features.
   - Potential outliers.
   - Dataset dimensions.
4. User selects the target column and problem type.
5. System performs automated preprocessing.
6. System splits the dataset into training and testing sets.
7. System selects suitable candidate algorithms.
8. Multiple candidate models are trained.
9. Models are evaluated using appropriate metrics.
10. Models are ranked.
11. Best model and experiment results are saved.
12. Web dashboard displays the results.

Initial supported problem types:

- Classification.
- Regression.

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

Model selection must consider the problem type and evaluation metrics.

Avoid data leakage and use appropriate preprocessing pipelines.

---

# 5. Technology Stack

| Component | Technology |
|---|---|
| Web frontend | React + TypeScript |
| Backend | Python + FastAPI |
| Mobile | Kotlin + XML |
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

- Set up Python virtual environment and dependencies.
- Verify the existing FastAPI application and endpoints; establish schemas, error handling, and reproducible dependencies.

## Phase 2 — Autonomous ML Engine

- Implement dataset upload, validation, and profiling.
- Implement preprocessing, feature engineering, and classification/regression pipelines.
- Implement model selection, training, evaluation, ranking, and persistence.

## Phase 3 — Experiment Tracking

- Integrate MLflow for experiment tracking, model artifacts, and experiment comparison.

## Phase 4 — Web Dashboard

- Build the React + TypeScript dashboard and integrate backend APIs for dataset, pipeline, and experiment workflows.

## Phase 5 — Monitoring and Automation

- Integrate Evidently and implement drift/performance monitoring, alerts, retraining workflows, and human approval.

## Phase 6 — Android Companion

- Build the Kotlin + XML Android companion for secure remote monitoring, notifications, and retraining approval.

## Phase 7 — Deployment

- Dockerize and deploy the backend, frontend, PostgreSQL, and MLflow; document production configuration.

---

# 8. Development Principles

1. Build real functionality, not just UI mockups.
2. Develop incrementally.
3. Verify every implementation milestone.
4. Do not mark unfinished work as completed.
5. Keep backend APIs modular.
6. Separate application logic from ML logic.
7. Write reusable and testable code.
8. Handle errors and edge cases.
9. Prevent data leakage during model training.
10. Prefer explainable automation over exaggerated claims of autonomy.
11. Avoid unnecessary complexity.
12. Document important architecture decisions.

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
