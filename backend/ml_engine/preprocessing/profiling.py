"""Dataset profiling and read-only quality analysis for preprocessing.

The functions in this module never mutate the input DataFrame. They produce
JSON-safe dictionaries that the API can return directly. Profiling is exact for
the uploaded dataset because uploads are capped by the application limit.
"""

from __future__ import annotations

import math
import re
from typing import Any

import numpy as np
import pandas as pd
from pandas.api.types import (
    is_bool_dtype,
    is_datetime64_any_dtype,
    is_numeric_dtype,
    is_object_dtype,
    is_string_dtype,
)

MAX_SAMPLE_VALUES = 5
MAX_TOP_VALUES = 10
MAX_PREVIEW_ROWS = 10
MAX_TARGET_SUGGESTIONS = 8
DATE_PARSE_SAMPLE = 200
DATE_PARSE_RATIO = 0.85
TARGET_NAME_PATTERN = re.compile(
    r"(^|[_\- ])(target|label|class|outcome|response|y|result|price|cost|revenue|sales|churn|fraud)([_\- ]|$)",
    re.IGNORECASE,
)
IDENTIFIER_NAME_PATTERN = re.compile(
    r"(^|[_\- ])(id|uuid|guid|key|code|index|identifier)([_\- ]|$)", re.IGNORECASE
)
MONTH_PATTERN = re.compile(
    r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", re.IGNORECASE
)


class ProfilingError(ValueError):
    """Raised when a dataset cannot be profiled with a safe interpretation."""


def _json_number(value: Any) -> float | int | None:
    """Return a finite JSON-safe number or ``None``."""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    if number.is_integer() and abs(number) < 2**53:
        return int(number)
    return number


def _json_value(value: Any) -> Any:
    """Convert pandas/numpy scalar values to JSON-safe primitives."""
    if value is None or value is pd.NA:
        return None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return _json_number(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, (pd.Timestamp,)):
        return value.isoformat()
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, (list, tuple, dict)):
        return value
    return str(value)


def _sample_values(series: pd.Series) -> list[str]:
    values: list[str] = []
    for value in series.dropna().head(MAX_SAMPLE_VALUES * 3):
        text = str(_json_value(value))
        text = text.strip()
        if text and text not in values:
            values.append(text[:200])
        if len(values) >= MAX_SAMPLE_VALUES:
            break
    return values


def _looks_like_textual_date(series: pd.Series) -> bool:
    """Avoid treating ordinary integers as nanoseconds since epoch."""
    sample = series.dropna()
    if sample.empty:
        return False
    sample = sample.head(DATE_PARSE_SAMPLE).astype("string")
    textual = 0
    for value in sample:
        text = str(value).strip()
        if not text:
            continue
        if any(separator in text for separator in ("-", "/", ":", ".")) or MONTH_PATTERN.search(text):
            textual += 1
    return textual / max(len(sample), 1) >= DATE_PARSE_RATIO


def _semantic_type(series: pd.Series) -> str:
    if is_bool_dtype(series):
        return "boolean"
    if is_datetime64_any_dtype(series):
        return "datetime"
    if is_numeric_dtype(series):
        return "numerical"
    if is_object_dtype(series) or is_string_dtype(series):
        if _looks_like_textual_date(series):
            parsed = pd.to_datetime(series, format="mixed", errors="coerce")
            if parsed.notna().sum() / max(series.notna().sum(), 1) >= DATE_PARSE_RATIO:
                return "datetime"
        return "categorical"
    return "other"


def _numeric_series(series: pd.Series) -> pd.Series:
    if is_bool_dtype(series):
        return series.astype("Float64")
    return pd.to_numeric(series, errors="coerce")


def _numeric_stats(series: pd.Series) -> dict[str, Any] | None:
    numeric = _numeric_series(series)
    infinite_count = int(np.isinf(numeric.dropna().to_numpy(dtype=float)).sum()) if len(numeric.dropna()) else 0
    finite = numeric.replace([np.inf, -np.inf], np.nan).dropna()
    if finite.empty:
        return {
            "count": 0,
            "infinite_count": infinite_count,
            "mean": None,
            "std": None,
            "min": None,
            "q1": None,
            "median": None,
            "q3": None,
            "max": None,
            "zeros": 0,
            "negative": 0,
            "skew": None,
        }
    values = finite.to_numpy(dtype=float)
    return {
        "count": int(values.size),
        "infinite_count": infinite_count,
        "mean": _json_number(values.mean()),
        "std": _json_number(values.std(ddof=1)) if values.size > 1 else 0,
        "min": _json_number(values.min()),
        "q1": _json_number(np.percentile(values, 25)),
        "median": _json_number(np.percentile(values, 50)),
        "q3": _json_number(np.percentile(values, 75)),
        "max": _json_number(values.max()),
        "zeros": int((values == 0).sum()),
        "negative": int((values < 0).sum()),
        "skew": _json_number(pd.Series(values).skew()) if values.size > 2 else None,
    }


def _top_values(series: pd.Series) -> list[dict[str, Any]]:
    counts = series.value_counts(dropna=False).head(MAX_TOP_VALUES)
    total = max(int(series.size), 1)
    items: list[dict[str, Any]] = []
    for value, count in counts.items():
        is_missing = bool(pd.isna(value)) if not isinstance(value, (list, dict)) else False
        items.append(
            {
                "value": "(missing)" if is_missing else str(_json_value(value))[:200],
                "count": int(count),
                "percentage": _json_number(round(int(count) * 100 / total, 2)),
                "missing": is_missing,
            }
        )
    return items


def profile_column(series: pd.Series, name: str, row_count: int) -> dict[str, Any]:
    semantic = _semantic_type(series)
    missing_count = int(series.isna().sum())
    unique_count = int(series.nunique(dropna=True))
    missing_percentage = _json_number(round(missing_count * 100 / row_count, 2)) if row_count else 0
    profile: dict[str, Any] = {
        "name": str(name),
        "dtype": str(series.dtype),
        "semantic_type": semantic,
        "missing_count": missing_count,
        "missing_percentage": missing_percentage,
        "unique_count": unique_count,
        "unique_percentage": _json_number(round(unique_count * 100 / row_count, 2)) if row_count else 0,
        "constant": unique_count <= 1,
        "all_missing": missing_count == row_count and row_count > 0,
        "identifier_candidate": (
            row_count >= 10
            and unique_count == row_count
            and (bool(IDENTIFIER_NAME_PATTERN.search(str(name))) or semantic != "numerical")
        ),
        "target_candidate": bool(TARGET_NAME_PATTERN.search(str(name))),
        "sample_values": _sample_values(series),
        "infinite_count": 0,
        "numeric_stats": None,
        "categorical_stats": None,
        "datetime_stats": None,
    }

    if semantic == "numerical":
        stats = _numeric_stats(series)
        profile["numeric_stats"] = stats
        profile["infinite_count"] = int(stats.get("infinite_count", 0)) if stats else 0
    elif semantic == "boolean":
        counts = series.value_counts(dropna=False)
        profile["categorical_stats"] = {
            "top_values": _top_values(series),
            "mode": next((item["value"] for item in _top_values(series)), None),
            "true_count": int(counts.get(True, 0)),
            "false_count": int(counts.get(False, 0)),
        }
    elif semantic == "categorical":
        top = _top_values(series)
        profile["categorical_stats"] = {
            "top_values": top,
            "mode": top[0]["value"] if top else None,
            "cardinality": unique_count,
        }
    elif semantic == "datetime":
        parsed = pd.to_datetime(series, format="mixed", errors="coerce")
        valid = parsed.dropna()
        profile["datetime_stats"] = {
            "valid_count": int(valid.size),
            "invalid_count": int(parsed.isna().sum() - series.isna().sum()),
            "min": valid.min().isoformat() if not valid.empty else None,
            "max": valid.max().isoformat() if not valid.empty else None,
        }
    return profile


def profile_columns(df: pd.DataFrame) -> list[dict[str, Any]]:
    return [profile_column(df[column], str(column), len(df)) for column in df.columns]


def _target_suggestions(columns: list[dict[str, Any]], row_count: int) -> list[dict[str, Any]]:
    suggestions: list[dict[str, Any]] = []
    for column in columns:
        name_match = bool(TARGET_NAME_PATTERN.search(column["name"]))
        cardinality = column["unique_count"]
        small_classification = 2 <= cardinality <= 20
        numeric_target = column["semantic_type"] == "numerical" and not column["identifier_candidate"]
        if not (name_match or small_classification or numeric_target):
            continue
        confidence = 0.45
        if name_match:
            confidence += 0.3
        if small_classification:
            confidence += 0.15
        if column["identifier_candidate"]:
            confidence -= 0.5
        if column["all_missing"] or column["constant"]:
            confidence = 0.0
        if row_count < 2:
            confidence = min(confidence, 0.2)
        suggestions.append(
            {
                "column": column["name"],
                "confidence": round(max(0.0, min(1.0, confidence)), 2),
                "reason": (
                    "Name suggests a target"
                    if name_match
                    else "Low-cardinality categorical feature"
                    if small_classification
                    else "Numerical feature that may be a regression target"
                ),
            }
        )
    suggestions.sort(key=lambda item: (-item["confidence"], item["column"].casefold()))
    return suggestions[:MAX_TARGET_SUGGESTIONS]


def _quality_issues(
    df: pd.DataFrame,
    columns: list[dict[str, Any]],
    duplicate_rows: int,
    missing_cells: int,
) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    total_cells = max(len(df) * len(df.columns), 1)
    missing_columns = [column["name"] for column in columns if column["missing_count"]]
    if missing_cells:
        missing_rows = int(df.isna().any(axis=1).sum())
        # All-missing columns are dropped by their own issue below, so they are
        # excluded here to avoid recommending an impute + drop combination.
        imputable = [
            column
            for column in columns
            if column["missing_count"] and not column["all_missing"]
        ]
        steps: list[dict[str, Any]] = []
        for column in imputable:
            if column["semantic_type"] == "numerical":
                strategy = "median"
            elif column["semantic_type"] in ("categorical", "boolean"):
                strategy = "mode"
            else:
                strategy = "drop_rows"
            steps.append(
                {
                    "operation": "impute_missing",
                    "column": column["name"],
                    "parameters": {"strategy": strategy},
                }
            )
        issues.append(
            {
                "severity": "warning" if missing_cells / total_cells < 0.2 else "critical",
                "code": "missing_values",
                "title": "Missing values",
                "message": f"{missing_cells} missing cell(s) across {len(missing_columns)} column(s).",
                "description": (
                    f"{missing_rows} row(s) contain at least one missing value. "
                    "Missing data can bias statistics and model training."
                ),
                "recommended_action": (
                    "Impute numerical columns with the median, categorical columns with the "
                    "most frequent value, and drop rows for other column types."
                ),
                "affected_rows": missing_rows,
                "columns": missing_columns,
                "recommended_steps": steps,
            }
        )
    all_missing = [column["name"] for column in columns if column["all_missing"]]
    if all_missing:
        issues.append(
            {
                "severity": "critical",
                "code": "all_missing_columns",
                "title": "Empty columns",
                "message": f"{len(all_missing)} column(s) contain no values and should be dropped or handled explicitly.",
                "description": (
                    "These columns have no usable values, so they cannot contribute "
                    "information to a model."
                ),
                "recommended_action": "Drop empty columns before applying other preprocessing steps.",
                "affected_rows": int(len(df)),
                "columns": all_missing,
                "recommended_steps": [
                    {"operation": "drop_column", "column": column, "parameters": {}}
                    for column in all_missing
                ],
            }
        )
    if duplicate_rows:
        issues.append(
            {
                "severity": "warning",
                "code": "duplicate_rows",
                "title": "Duplicate rows",
                "message": f"{duplicate_rows} duplicate row(s) were detected.",
                "description": (
                    "Repeated rows can over-represent patterns and leak information "
                    "between training and evaluation splits."
                ),
                "recommended_action": "Remove duplicate rows, keeping the first occurrence.",
                "affected_rows": duplicate_rows,
                "columns": list(df.columns.astype(str)),
                "recommended_steps": [
                    {"operation": "remove_duplicates", "parameters": {"keep": "first"}}
                ],
            }
        )
    constant = [column["name"] for column in columns if column["constant"] and not column["all_missing"]]
    if constant:
        issues.append(
            {
                "severity": "warning",
                "code": "constant_columns",
                "title": "Constant columns",
                "message": f"{len(constant)} constant column(s) carry no predictive variation.",
                "description": (
                    "A column with a single distinct value adds no signal and can "
                    "complicate some encoders and scalers."
                ),
                "recommended_action": "Remove constant columns from the working dataset.",
                "affected_rows": int(len(df)),
                "columns": constant,
                "recommended_steps": [
                    {"operation": "remove_constant_cols", "parameters": {}}
                ],
            }
        )
    identifiers = [column["name"] for column in columns if column["identifier_candidate"]]
    if identifiers:
        issues.append(
            {
                "severity": "info",
                "code": "identifier_columns",
                "title": "Identifier-like columns",
                "message": f"{len(identifiers)} identifier-like column(s) may need to be excluded from training.",
                "description": (
                    "Columns with mostly unique values often behave like row ids "
                    "rather than useful features."
                ),
                "recommended_action": "Review these columns and drop identifier-like columns before training if they are row ids.",
                "affected_rows": int(len(df)),
                "columns": identifiers,
                "recommended_steps": [
                    {"operation": "drop_column", "column": column, "parameters": {}}
                    for column in identifiers
                ],
            }
        )
    infinite = [column["name"] for column in columns if column["infinite_count"]]
    if infinite:
        issues.append(
            {
                "severity": "warning",
                "code": "infinite_values",
                "title": "Infinite values",
                "message": f"{len(infinite)} numerical column(s) contain infinite values that cannot be scaled safely.",
                "description": (
                    "Positive or negative infinity is not a finite number and breaks "
                    "many statistical transformations."
                ),
                "recommended_action": "Replace infinite values with missing values and then impute or drop those rows.",
                "affected_rows": int(df.isin([float("inf"), float("-inf")]).any(axis=1).sum()),
                "columns": infinite,
                "recommended_steps": [],
            }
        )
    # Outlier detection (IQR) for numerical, non-identifier, non-constant columns.
    # Reported for user review because handling requires choosing a method and
    # threshold, so there is no single safe automatic operation to apply.
    outlier_columns: list[dict[str, Any]] = []
    outlier_mask = pd.Series(False, index=df.index)
    for column in columns:
        if (
            column["semantic_type"] != "numerical"
            or column["identifier_candidate"]
            or column["all_missing"]
            or column["constant"]
        ):
            continue
        series = pd.to_numeric(df[column["name"]], errors="coerce").replace(
            [np.inf, -np.inf], np.nan
        )
        valid = series.dropna()
        if valid.empty or valid.nunique() <= 1:
            continue
        q1 = float(valid.quantile(0.25))
        q3 = float(valid.quantile(0.75))
        iqr = q3 - q1
        if iqr <= 0:
            continue
        lower = q1 - 1.5 * iqr
        upper = q3 + 1.5 * iqr
        mask = series.notna() & ((series < lower) | (series > upper))
        outlier_count = int(mask.sum())
        if outlier_count:
            outlier_columns.append(
                {
                    "name": column["name"],
                    "outlier_count": outlier_count,
                    "total": int(valid.size),
                    "lower_bound": lower,
                    "upper_bound": upper,
                }
            )
            outlier_mask = outlier_mask | mask
    if outlier_columns:
        issues.append(
            {
                "severity": "warning",
                "code": "outliers",
                "title": "Outliers",
                "message": f"{len(outlier_columns)} numerical column(s) contain outlier value(s) outside the expected range.",
                "description": (
                    "Outliers are values far outside the typical range (beyond 1.5× the "
                    "interquartile range). They can skew scaling and some model fits."
                ),
                "recommended_action": "Review the affected columns and choose to cap, remove rows, or replace outliers with the median. Capping is recommended as a reversible first step.",
                "affected_rows": int(outlier_mask.sum()),
                "columns": [col["name"] for col in outlier_columns],
                "recommended_steps": [
                    {
                        "operation": "handle_outliers",
                        "column": [col["name"] for col in outlier_columns],
                        "parameters": {"method": "iqr", "threshold": 1.5, "handling": "cap"},
                    }
                ],
                "outlier_columns": outlier_columns,
            }
        )
    high_cardinality = [
        column["name"]
        for column in columns
        if column["semantic_type"] == "categorical"
        and column["unique_count"] > 20
        and column["unique_percentage"] > 50
        and not column["identifier_candidate"]
    ]
    if high_cardinality:
        issues.append(
            {
                "severity": "warning",
                "code": "high_cardinality",
                "title": "High-cardinality categories",
                "message": f"{len(high_cardinality)} high-cardinality categorical column(s) may create many encoded features.",
                "description": (
                    "Categorical columns with many distinct values can produce wide "
                    "encoded matrices and sparse features."
                ),
                "recommended_action": "Group rare categories or choose a target-aware encoding strategy.",
                "affected_rows": int(len(df)),
                "columns": high_cardinality,
                "recommended_steps": [],
            }
        )
    return issues


def build_profile(df: pd.DataFrame, target_column: str | None = None) -> dict[str, Any]:
    """Build a complete, JSON-safe quality profile for a DataFrame."""
    if not isinstance(df, pd.DataFrame):
        raise ProfilingError("Dataset could not be represented as tabular data")
    row_count = int(len(df))
    column_count = int(len(df.columns))
    if column_count == 0:
        raise ProfilingError("Dataset must contain at least one column")
    if target_column is not None and target_column not in df.columns:
        raise ProfilingError(f"Target column '{target_column}' does not exist in the dataset")

    columns = profile_columns(df)
    missing_cells = int(df.isna().sum().sum())
    total_cells = max(row_count * column_count, 1)
    duplicate_rows = int(df.duplicated().sum()) if row_count else 0
    complete_rows = int(df.dropna().shape[0]) if row_count else 0
    preview_frame = df.head(MAX_PREVIEW_ROWS).copy()
    preview_rows: list[list[str]] = []
    for _, row in preview_frame.iterrows():
        preview_rows.append(
            ["" if pd.isna(value) else str(_json_value(value))[:500] for value in row.tolist()]
        )

    numeric_count = sum(1 for column in columns if column["semantic_type"] == "numerical")
    categorical_count = sum(1 for column in columns if column["semantic_type"] == "categorical")
    return {
        "dataset_id": None,
        "name": None,
        "row_count": row_count,
        "column_count": column_count,
        "missing_cells": missing_cells,
        "missing_percentage": _json_number(round(missing_cells * 100 / total_cells, 2)),
        "complete_rows": complete_rows,
        "complete_percentage": _json_number(round(complete_rows * 100 / max(row_count, 1), 2)),
        "duplicate_rows": duplicate_rows,
        "duplicate_percentage": _json_number(round(duplicate_rows * 100 / max(row_count, 1), 2)),
        "numeric_column_count": numeric_count,
        "categorical_column_count": categorical_count,
        "constant_columns": [column["name"] for column in columns if column["constant"]],
        "identifier_columns": [column["name"] for column in columns if column["identifier_candidate"]],
        "target_column": target_column,
        "target_suggestions": _target_suggestions(columns, row_count),
        "quality_issues": _quality_issues(df, columns, duplicate_rows, missing_cells),
        "columns": columns,
        "preview": {"columns": [str(column) for column in df.columns], "rows": preview_rows},
    }


def missing_analysis(df: pd.DataFrame, columns: list[str] | None = None) -> dict[str, Any]:
    """Return per-column missingness plus strategy recommendations."""
    selected = [str(column) for column in df.columns] if not columns else [str(column) for column in columns]
    unknown = [column for column in selected if column not in df.columns]
    if unknown:
        raise ProfilingError(f"Unknown column(s): {', '.join(unknown)}")
    row_count = int(len(df))
    items: list[dict[str, Any]] = []
    for column in selected:
        series = df[column]
        semantic = _semantic_type(series)
        missing_count = int(series.isna().sum())
        missing_percentage = round(missing_count * 100 / row_count, 2) if row_count else 0
        if row_count and missing_count == row_count:
            recommended = ["drop_column", "constant"]
        elif semantic == "numerical":
            recommended = ["median", "mean", "constant", "drop_rows"]
        else:
            recommended = ["mode", "constant", "drop_rows"]
        items.append(
            {
                "column": column,
                "dtype": str(series.dtype),
                "semantic_type": semantic,
                "missing_count": missing_count,
                "missing_percentage": _json_number(missing_percentage),
                "all_missing": bool(row_count and missing_count == row_count),
                "recommended_strategies": recommended,
            }
        )
    affected = sum(1 for item in items if item["missing_count"])
    return {
        "row_count": row_count,
        "column_count": len(df.columns),
        "columns_with_missing": affected,
        "total_missing_cells": sum(item["missing_count"] for item in items),
        "columns": items,
    }


def duplicate_analysis(
    df: pd.DataFrame,
    columns: list[str] | None = None,
    keep: str = "first",
) -> dict[str, Any]:
    """Return duplicate counts and a bounded preview of duplicate rows."""
    subset = [str(column) for column in columns] if columns else None
    if subset:
        unknown = [column for column in subset if column not in df.columns]
        if unknown:
            raise ProfilingError(f"Unknown column(s): {', '.join(unknown)}")
    if keep not in {"first", "last"}:
        raise ProfilingError("Duplicate keep must be 'first' or 'last'")
    duplicated_mask = df.duplicated(subset=subset, keep=keep)
    duplicate_count = int(duplicated_mask.sum())
    preview_indices = [int(index) for index in df.index[duplicated_mask][:20]]
    preview_rows: list[dict[str, Any]] = []
    for index in preview_indices:
        row = df.loc[index]
        preview_rows.append(
            {
                "index": index,
                "values": {
                    str(column): ("" if pd.isna(row[column]) else str(_json_value(row[column]))[:500])
                    for column in df.columns
                },
            }
        )
    group_count = 0
    if duplicate_count:
        key_frame = df[subset] if subset else df
        group_count = int(key_frame[duplicated_mask | key_frame.duplicated(subset=subset, keep=False)].drop_duplicates().shape[0])
    return {
        "row_count": int(len(df)),
        "duplicate_rows": duplicate_count,
        "duplicate_percentage": _json_number(round(duplicate_count * 100 / max(len(df), 1), 2)),
        "unique_rows": int(len(df) - duplicate_count),
        "duplicate_groups": group_count,
        "columns": subset or [str(column) for column in df.columns],
        "keep": keep,
        "preview": preview_rows,
        "truncated": duplicate_count > len(preview_rows),
    }


def _outlier_bounds(values: pd.Series, method: str, threshold: float) -> dict[str, Any]:
    numeric = pd.to_numeric(values, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
    if numeric.empty:
        return {"valid_count": 0, "bounds": None}
    if method == "iqr":
        q1 = float(numeric.quantile(0.25))
        q3 = float(numeric.quantile(0.75))
        iqr = q3 - q1
        lower = q1 - threshold * iqr
        upper = q3 + threshold * iqr
        center = float(numeric.median())
    elif method == "zscore":
        mean = float(numeric.mean())
        std = float(numeric.std(ddof=0))
        if not math.isfinite(std) or std == 0:
            return {"valid_count": int(numeric.size), "bounds": None}
        lower = mean - threshold * std
        upper = mean + threshold * std
        center = float(numeric.median())
    else:
        raise ProfilingError("Outlier method must be 'iqr' or 'zscore'")
    return {
        "valid_count": int(numeric.size),
        "bounds": {
            "lower": lower,
            "upper": upper,
            "center": center,
            "q1": float(numeric.quantile(0.25)),
            "q3": float(numeric.quantile(0.75)),
            "mean": float(numeric.mean()),
            "std": float(numeric.std(ddof=0)) if numeric.size > 1 else 0.0,
        },
    }


def outlier_analysis(
    df: pd.DataFrame,
    columns: list[str],
    method: str = "iqr",
    threshold: float | None = None,
    handling: str = "none",
) -> dict[str, Any]:
    """Return outlier bounds/counts and optional before/after handling stats."""
    if not columns:
        raise ProfilingError("Select at least one numerical column for outlier analysis")
    unknown = [column for column in columns if column not in df.columns]
    if unknown:
        raise ProfilingError(f"Unknown column(s): {', '.join(unknown)}")
    if method not in {"iqr", "zscore"}:
        raise ProfilingError("Outlier method must be 'iqr' or 'zscore'")
    if handling not in {"none", "remove_rows", "cap", "median"}:
        raise ProfilingError("Outlier handling must be 'none', 'remove_rows', 'cap', or 'median'")
    if threshold is None:
        threshold = 1.5 if method == "iqr" else 3.0
    if not math.isfinite(threshold) or threshold <= 0:
        raise ProfilingError("Outlier threshold must be a positive number")

    results: list[dict[str, Any]] = []
    remove_mask = pd.Series(False, index=df.index)
    working = df.copy(deep=False)
    for column in columns:
        series = df[column]
        computed = _outlier_bounds(series, method, threshold)
        bounds = computed["bounds"]
        numeric = pd.to_numeric(series, errors="coerce").replace([np.inf, -np.inf], np.nan)
        if bounds is None:
            results.append(
                {
                    "column": column,
                    "method": method,
                    "threshold": threshold,
                    "valid_count": computed["valid_count"],
                    "outlier_count": 0,
                    "outlier_percentage": 0,
                    "lower_bound": None,
                    "upper_bound": None,
                    "min": _json_number(numeric.min()) if numeric.notna().any() else None,
                    "max": _json_number(numeric.max()) if numeric.notna().any() else None,
                    "handling": handling,
                    "affected": 0,
                    "note": "Column has no usable variation for this method.",
                }
            )
            continue
        mask = numeric.notna() & ((numeric < bounds["lower"]) | (numeric > bounds["upper"]))
        outlier_count = int(mask.sum())
        affected = 0
        if handling == "remove_rows":
            remove_mask = remove_mask | mask
            affected = outlier_count
        elif handling == "cap":
            capped = numeric.clip(lower=bounds["lower"], upper=bounds["upper"])
            changed = mask & (capped != numeric)
            working[column] = capped
            affected = int(changed.sum())
        elif handling == "median":
            changed = mask
            working.loc[changed, column] = bounds["center"]
            affected = int(changed.sum())
        after_values = pd.to_numeric(working[column], errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
        results.append(
            {
                "column": column,
                "method": method,
                "threshold": threshold,
                "valid_count": computed["valid_count"],
                "outlier_count": outlier_count,
                "outlier_percentage": _json_number(round(outlier_count * 100 / max(computed["valid_count"], 1), 2)),
                "lower_bound": _json_number(bounds["lower"]),
                "upper_bound": _json_number(bounds["upper"]),
                "min": _json_number(numeric.min()),
                "max": _json_number(numeric.max()),
                "after_min": _json_number(after_values.min()) if not after_values.empty else None,
                "after_max": _json_number(after_values.max()) if not after_values.empty else None,
                "handling": handling,
                "affected": affected,
            }
        )
    if handling == "remove_rows":
        working = working.loc[~remove_mask]
    return {
        "row_count_before": int(len(df)),
        "row_count_after": int(len(working)),
        "rows_removed": int(remove_mask.sum()) if handling == "remove_rows" else 0,
        "columns": results,
        "handling": handling,
    }
