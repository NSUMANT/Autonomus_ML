"""Model training engine for initial Pipeline training.

The helpers here are intentionally independent of FastAPI and SQLAlchemy so
they can be reused by future retraining jobs. Every transformation is fitted
on the training split only and saved alongside the candidate artifact.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    r2_score,
    recall_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import LabelEncoder, OneHotEncoder, StandardScaler
from sklearn.svm import SVC, SVR
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor

try:  # XGBoost is optional at import time so a missing wheel is reported per candidate.
    from xgboost import XGBClassifier, XGBRegressor
except ImportError:  # pragma: no cover - exercised only when the dependency is absent
    XGBClassifier = None  # type: ignore[assignment]
    XGBRegressor = None  # type: ignore[assignment]


CLASSIFICATION_ALGORITHMS = [
    "Logistic Regression",
    "Decision Tree",
    "Random Forest",
    "XGBoost",
    "Support Vector Machine",
]
REGRESSION_ALGORITHMS = [
    "Linear Regression",
    "Decision Tree Regressor",
    "Random Forest Regressor",
    "XGBoost Regressor",
    "Support Vector Regressor",
]
MIN_TRAINING_ROWS = 10


class TrainingError(ValueError):
    """A user-facing training configuration or data error."""


@dataclass
class CandidateResult:
    algorithm: str
    metrics: dict[str, Any]
    parameters: dict[str, Any]
    model_artifact_path: str
    preprocessing_artifact_path: str


def algorithms_for(problem_type: str) -> list[str]:
    if problem_type == "classification":
        return list(CLASSIFICATION_ALGORITHMS)
    if problem_type == "regression":
        return list(REGRESSION_ALGORITHMS)
    raise TrainingError("Problem type must be classification or regression")


def _build_estimator(problem_type: str, algorithm: str, random_state: int):
    if problem_type == "classification":
        if algorithm == "Logistic Regression":
            return LogisticRegression(max_iter=2000, random_state=random_state)
        if algorithm == "Decision Tree":
            return DecisionTreeClassifier(random_state=random_state)
        if algorithm == "Random Forest":
            return RandomForestClassifier(
                n_estimators=200, random_state=random_state, n_jobs=-1
            )
        if algorithm == "XGBoost":
            if XGBClassifier is None:
                raise TrainingError("XGBoost is not installed on the training server")
            return XGBClassifier(
                n_estimators=200,
                max_depth=4,
                learning_rate=0.1,
                subsample=0.9,
                colsample_bytree=0.9,
                random_state=random_state,
                n_jobs=-1,
                eval_metric="logloss",
            )
        if algorithm == "Support Vector Machine":
            return SVC(random_state=random_state)
    else:
        if algorithm == "Linear Regression":
            return LinearRegression()
        if algorithm == "Decision Tree Regressor":
            return DecisionTreeRegressor(random_state=random_state)
        if algorithm == "Random Forest Regressor":
            return RandomForestRegressor(
                n_estimators=200, random_state=random_state, n_jobs=-1
            )
        if algorithm == "XGBoost Regressor":
            if XGBRegressor is None:
                raise TrainingError("XGBoost is not installed on the training server")
            return XGBRegressor(
                n_estimators=200,
                max_depth=4,
                learning_rate=0.1,
                subsample=0.9,
                colsample_bytree=0.9,
                random_state=random_state,
                n_jobs=-1,
                eval_metric="rmse",
            )
        if algorithm == "Support Vector Regressor":
            return SVR()
    raise TrainingError(f"Unsupported algorithm for {problem_type}: {algorithm}")


def _build_preprocessor(
    frame: pd.DataFrame,
    numeric_columns: list[str],
    categorical_columns: list[str],
    impute_missing: bool,
) -> ColumnTransformer:
    transformers: list[tuple[str, Pipeline, list[str]]] = []

    if numeric_columns:
        numeric_steps: list[tuple[str, Any]] = []
        if impute_missing:
            numeric_steps.append(("impute", SimpleImputer(strategy="median")))
        numeric_steps.append(("scale", StandardScaler()))
        transformers.append(("numeric", Pipeline(numeric_steps), numeric_columns))

    if categorical_columns:
        categorical_steps: list[tuple[str, Any]] = []
        if impute_missing:
            categorical_steps.append(("impute", SimpleImputer(strategy="most_frequent")))
        categorical_steps.append(
            (
                "encode",
                OneHotEncoder(
                    handle_unknown="ignore",
                    max_categories=25,
                    sparse_output=False,
                ),
            )
        )
        transformers.append(("categorical", Pipeline(categorical_steps), categorical_columns))

    if not transformers:
        raise TrainingError("The dataset has no usable feature columns")

    return ColumnTransformer(transformers, remainder="drop", sparse_threshold=1.0)


def _prepare_features(
    frame: pd.DataFrame,
    target_column: str,
    problem_type: str,
    preprocessing_enabled: bool,
    preprocessing_config: dict[str, Any],
) -> tuple[pd.DataFrame, pd.Series, list[str], list[str], bool]:
    if target_column not in frame.columns:
        raise TrainingError(f"Target column '{target_column}' was not found in the dataset")

    data = frame.dropna(subset=[target_column]).copy()
    if preprocessing_enabled and preprocessing_config.get("remove_duplicates"):
        data = data.drop_duplicates()

    if len(data) < MIN_TRAINING_ROWS:
        raise TrainingError(
            f"At least {MIN_TRAINING_ROWS} rows with a target value are required to train"
        )

    features = data.drop(columns=[target_column])
    # Columns that are entirely empty cannot contribute to a model.
    features = features.loc[:, ~features.isna().all(axis=0)]
    if features.shape[1] == 0:
        raise TrainingError("The dataset has no feature columns besides the target")

    target = data[target_column]
    impute_missing = not preprocessing_enabled or bool(
        preprocessing_config.get("impute_missing", True)
    )
    if not impute_missing:
        complete_rows = features.notna().all(axis=1)
        features = features.loc[complete_rows]
        target = target.loc[complete_rows]
        if len(features) < MIN_TRAINING_ROWS:
            raise TrainingError(
                "Too few complete rows remain when missing-value imputation is disabled"
            )

    if problem_type == "regression":
        numeric_target = pd.to_numeric(target, errors="coerce")
        valid_rows = numeric_target.notna()
        features = features.loc[valid_rows]
        target = numeric_target.loc[valid_rows].astype(float)
        if len(target) < MIN_TRAINING_ROWS:
            raise TrainingError(
                f"The regression target needs at least {MIN_TRAINING_ROWS} numeric values"
            )
    else:
        target = target.astype(str)
        if target.nunique() < 2:
            raise TrainingError("Classification requires at least two target classes")

    numeric_columns = list(features.select_dtypes(include=[np.number]).columns)
    categorical_columns = [column for column in features.columns if column not in numeric_columns]
    for column in categorical_columns:
        features[column] = features[column].map(
            lambda value: value if pd.isna(value) else str(value)
        )

    return features, target, numeric_columns, categorical_columns, impute_missing


def _classification_metrics(y_true, y_pred, labels: list[int]) -> dict[str, Any]:
    return {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "precision": float(precision_score(y_true, y_pred, average="weighted", zero_division=0)),
        "recall": float(recall_score(y_true, y_pred, average="weighted", zero_division=0)),
        "f1": float(f1_score(y_true, y_pred, average="weighted", zero_division=0)),
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=labels).tolist(),
        "labels": labels,
    }


def _regression_metrics(y_true, y_pred) -> dict[str, Any]:
    mse = float(mean_squared_error(y_true, y_pred))
    return {
        "mae": float(mean_absolute_error(y_true, y_pred)),
        "mse": mse,
        "rmse": float(mse**0.5),
        "r2": float(r2_score(y_true, y_pred)),
    }


def _split(
    features: pd.DataFrame,
    target: pd.Series,
    problem_type: str,
    test_size: float,
    random_state: int,
):
    if len(features) < MIN_TRAINING_ROWS:
        raise TrainingError(
            f"At least {MIN_TRAINING_ROWS} rows are required to create a training split"
        )
    stratify = None
    if problem_type == "classification":
        counts = target.value_counts()
        if len(counts) >= 2 and int(counts.min()) >= 2:
            stratify = target
    try:
        return train_test_split(
            features,
            target,
            test_size=test_size,
            random_state=random_state,
            stratify=stratify,
        )
    except ValueError:
        # A small dataset can make stratification impossible; fall back to a
        # deterministic random split rather than failing the whole candidate.
        return train_test_split(
            features,
            target,
            test_size=test_size,
            random_state=random_state,
        )


def train_candidate(
    frame: pd.DataFrame,
    target_column: str,
    problem_type: str,
    algorithm: str,
    output_dir: Path,
    *,
    candidate_id: uuid.UUID | str | None = None,
    preprocessing_enabled: bool = False,
    preprocessing_config: dict[str, Any] | None = None,
    test_size: float = 0.2,
    random_state: int = 42,
) -> CandidateResult:
    """Train one algorithm and persist the fitted pipeline and preprocessor."""
    config = dict(preprocessing_config or {})
    if algorithm not in algorithms_for(problem_type):
        raise TrainingError(f"Unsupported algorithm for {problem_type}: {algorithm}")

    features, target, numeric_columns, categorical_columns, impute_missing = _prepare_features(
        frame,
        target_column,
        problem_type,
        preprocessing_enabled,
        config,
    )

    encoder: LabelEncoder | None = None
    labels: list[int] = []
    if problem_type == "classification":
        encoder = LabelEncoder().fit(target)
        target = pd.Series(encoder.transform(target), index=target.index)
        labels = list(range(len(encoder.classes_)))

    features_train, features_test, target_train, target_test = _split(
        features, target, problem_type, test_size, random_state
    )
    if len(target_test) == 0:
        raise TrainingError("The training split produced an empty test set")

    preprocessor = _build_preprocessor(
        features_train, numeric_columns, categorical_columns, impute_missing
    )
    estimator = _build_estimator(problem_type, algorithm, random_state)
    pipeline = Pipeline([("preprocess", preprocessor), ("model", estimator)])
    pipeline.fit(features_train, target_train)
    predictions = pipeline.predict(features_test)

    if problem_type == "classification":
        metrics = _classification_metrics(target_test, predictions, labels)
        if encoder is not None:
            metrics["class_labels"] = [str(label) for label in encoder.classes_]
    else:
        metrics = _regression_metrics(target_test, predictions)

    metrics.update(
        {
            "train_rows": int(len(target_train)),
            "test_rows": int(len(target_test)),
            "feature_count": int(features.shape[1]),
        }
    )
    parameters = {
        "algorithm": algorithm,
        "test_size": test_size,
        "random_state": random_state,
        "preprocessing_enabled": preprocessing_enabled,
        "preprocessing_config": config,
        "target_column": target_column,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    artifact_id = str(candidate_id or uuid.uuid4())
    model_path = output_dir / f"{artifact_id}.joblib"
    preprocessing_path = output_dir / f"{artifact_id}_preprocessing.joblib"
    joblib.dump(pipeline, model_path)
    joblib.dump(pipeline.named_steps["preprocess"], preprocessing_path)

    return CandidateResult(
        algorithm=algorithm,
        metrics=metrics,
        parameters=parameters,
        model_artifact_path=str(model_path),
        preprocessing_artifact_path=str(preprocessing_path),
    )
