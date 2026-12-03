import pickle
import uuid
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


class Preprocessor:
    def __init__(self, config: dict[str, Any] | None = None):
        self.config = config or {}
        self.pipeline: Pipeline | None = None
        self.feature_names_in_: list[str] | None = None
        self.numeric_features_: list[str] = []
        self.categorical_features_: list[str] = []

    def fit(self, df: pd.DataFrame) -> "Preprocessor":
        self.feature_names_in_ = df.columns.tolist()

        self.numeric_features_ = df.select_dtypes(include=[np.number]).columns.tolist()
        self.categorical_features_ = df.select_dtypes(exclude=[np.number]).columns.tolist()

        numeric_transformer = Pipeline(
            steps=[
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
            ]
        )

        categorical_transformer = Pipeline(
            steps=[
                ("imputer", SimpleImputer(strategy="most_frequent")),
                ("encoder", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
            ]
        )

        preprocessor = ColumnTransformer(
            transformers=[
                ("num", numeric_transformer, self.numeric_features_),
                ("cat", categorical_transformer, self.categorical_features_),
            ],
            remainder="drop",
        )

        self.pipeline = Pipeline(steps=[("preprocessor", preprocessor)])
        self.pipeline.fit(df)

        return self

    def transform(self, df: pd.DataFrame) -> np.ndarray:
        if self.pipeline is None:
            raise ValueError("Preprocessor not fitted. Call fit() first.")
        return self.pipeline.transform(df)

    def fit_transform(self, df: pd.DataFrame) -> np.ndarray:
        return self.fit(df).transform(df)

    def get_feature_names_out(self) -> list[str]:
        if self.pipeline is None:
            raise ValueError("Preprocessor not fitted. Call fit() first.")
        return self.pipeline.get_feature_names_out().tolist()

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as f:
            pickle.dump(
                {
                    "config": self.config,
                    "pipeline": self.pipeline,
                    "feature_names_in_": self.feature_names_in_,
                    "numeric_features_": self.numeric_features_,
                    "categorical_features_": self.categorical_features_,
                },
                f,
            )

    @classmethod
    def load(cls, path: Path) -> "Preprocessor":
        with path.open("rb") as f:
            data = pickle.load(f)
        preprocessor = cls(config=data["config"])
        preprocessor.pipeline = data["pipeline"]
        preprocessor.feature_names_in_ = data["feature_names_in_"]
        preprocessor.numeric_features_ = data["numeric_features_"]
        preprocessor.categorical_features_ = data["categorical_features_"]
        return preprocessor


def apply_preprocessing(
    df: pd.DataFrame,
    config: dict[str, Any],
    target_column: str | None = None,
) -> tuple[pd.DataFrame, Preprocessor]:
    preprocessor = Preprocessor(config=config)
    has_target = target_column is not None and target_column in df.columns
    features = df.drop(columns=[target_column]) if has_target else df

    preprocessor.fit(features)

    transformed = preprocessor.transform(features)
    feature_names = preprocessor.get_feature_names_out()
    result_df = pd.DataFrame(transformed, columns=feature_names)

    if has_target:
        result_df[target_column] = df[target_column].values

    return result_df, preprocessor


def create_preprocessed_version(
    source_df: pd.DataFrame,
    config: dict[str, Any],
    target_column: str | None,
    upload_dir: Path,
    user_id: str,
    source_dataset_id: str,
    original_filename: str,
) -> tuple[pd.DataFrame, Preprocessor, Path, dict[str, Any]]:
    processed_df, preprocessor = apply_preprocessing(source_df, config, target_column)

    version_id = uuid.uuid4()
    storage_key = f"{user_id}/preprocessed/{source_dataset_id}_{version_id}.csv"
    file_path = upload_dir / storage_key
    file_path.parent.mkdir(parents=True, exist_ok=True)

    processed_df.to_csv(file_path, index=False)

    file_size = file_path.stat().st_size
    columns = [
        {"name": str(col), "data_type": str(dtype)}
        for col, dtype in zip(processed_df.columns, processed_df.dtypes, strict=True)
    ]

    metadata = {
        "storage_key": storage_key,
        "file_size": file_size,
        "row_count": len(processed_df),
        "column_count": len(processed_df.columns),
        "columns": columns,
        "preprocessing_config": config,
    }

    return processed_df, preprocessor, file_path, metadata