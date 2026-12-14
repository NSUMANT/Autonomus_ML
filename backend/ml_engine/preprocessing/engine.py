"""Core preprocessing engine for the Autonomous ML Engineer platform.

This module provides all data preprocessing operations as pure functions
that never mutate the input DataFrame. All operations are serializable and
stateless where possible, enabling safe pipeline construction, configuration
saving/reloading, and reproducible preprocessing.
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

from .profiling import (
    ProfilingError,
    _json_number,
    _json_value,
    _sample_values,
    _looks_like_textual_date,
    _semantic_type,
    _numeric_series,
    _numeric_stats,
    _top_values,
    profile_column,
    profile_columns,
    _target_suggestions,
    _quality_issues,
    build_profile,
    missing_analysis,
    duplicate_analysis,
    _outlier_bounds,
    outlier_analysis,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MAX_PREVIEW_ROWS = 10
MAX_TOP_VALUES = 10
MAX_SAMPLE_VALUES = 5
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

# ---------------------------------------------------------------------------
# Type helpers
# ---------------------------------------------------------------------------

def to_json_scalar(value: Any) -> Any:
    """Convert a pandas/numpy scalar to a JSON-safe primitive."""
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
    if isinstance(value, (pd.Timedelta,)):
        return str(value)
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, (list, tuple, dict)):
        return value
    return str(value)


def to_json_series_values(series: pd.Series) -> list[Any]:
    """Convert series values to JSON-safe list, handling NA/NaN/None."""
    result: list[Any] = []
    for v in series.tolist():
        result.append(to_json_scalar(v))
    return result


def to_json_dict(d: dict[str, Any]) -> dict[str, Any]:
    """Recursively convert dict values to JSON-safe types."""
    result: dict[str, Any] = {}
    for k, v in d.items():
        result[k] = _json_safe(v)
    return result


def _json_safe(value: Any) -> Any:
    """Recursively convert arbitrary operation output to JSON-safe primitives.

    Encoding and scaling helpers use small dataclasses/objects internally for
    fitted state. Reports persisted in JSON columns must never contain those
    objects, otherwise SQLAlchemy raises "not JSON serializable" at commit time.
    """
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v) for v in value]
    if isinstance(value, np.ndarray):
        return [_json_safe(v) for v in value.tolist()]
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        return _json_safe(to_dict())
    return to_json_scalar(value)


def _step_columns(column: str | list[str] | None) -> list[str]:
    """Normalize a step's column field to a list of column names."""
    if column is None:
        return []
    if isinstance(column, (list, tuple)):
        return [str(item) for item in column if item is not None and str(item) != ""]
    return [str(column)]


# ---------------------------------------------------------------------------
# Data type conversion
# ---------------------------------------------------------------------------

def convert_column_type(
    df: pd.DataFrame,
    column: str,
    target_type: str,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Convert a column to the target dtype. Returns new df and conversion report."""
    if column not in df.columns:
        raise ProfilingError(f"Column '{column}' not found in DataFrame")

    series = df[column].copy()
    report: dict[str, Any] = {
        "column": column,
        "original_dtype": str(series.dtype),
        "target_type": target_type,
        "errors": [],
        "invalid_count": 0,
        "invalid_values": [],
    }

    if target_type == "integer":
        # Try coerce first, then attempt integer-only conversion
        coerced = pd.to_numeric(series, errors="coerce")
        na_count = int(coerced.isna().sum())
        if na_count > 0:
            # Check if NAs are from original missing values
            original_na = int(series.isna().sum())
            if na_count > original_na:
                # Some values failed conversion
                failed_mask = coerced.isna() & series.notna()
                failed_vals = series[failed_mask].tolist()[:10]
                report["invalid_values"] = [str(_json_value(v))[:100] for v in failed_vals]
                report["invalid_count"] = len(failed_vals)
        try:
            result = coerced.astype("Int64")  # nullable integer
        except (ValueError, TypeError) as exc:
            report["errors"].append(str(exc))
            raise ProfilingError(f"Cannot convert column '{column}' to integer") from exc

    elif target_type == "float":
        coerced = pd.to_numeric(series, errors="coerce")
        result = coerced.astype("Float64")

    elif target_type == "boolean":
        # Accept true/false/text values
        lowered = series.astype(str).str.strip().str.lower()
        mapping = {
            "true": True,
            "false": False,
            "yes": True,
            "no": False,
            "y": True,
            "n": False,
            "1": True,
            "0": False,
        }
        # Try direct mapping first
        mapped = lowered.map(mapping)
        unmapped = mapped.isna() & series.notna()
        if unmapped.sum() > 0:
            # Try numeric conversion
            try:
                result = pd.to_numeric(series, errors="coerce").astype("Float64").astype("boolean")
            except (ValueError, TypeError):
                # Final fallback: keep original, mark errors
                report["errors"].append("Could not parse boolean values")
                result = series.astype("string")
        else:
            result = mapped

    elif target_type == "string":
        result = series.astype(str)

    elif target_type == "category":
        result = series.astype("category")

    elif target_type == "datetime":
        # Try multiple parse strategies
        parsed = pd.to_datetime(series, errors="coerce")
        invalid = int(parsed.isna().sum() - series.isna().sum())
        if invalid > 0 and invalid / max(len(series), 1) > 0.5:
            # More than half failed - report and keep as string
            report["errors"].append(f" {invalid} of {len(series)} values could not be parsed as datetime")
            result = series.astype(str)
        else:
            result = parsed

    else:
        raise ProfilingError(f"Unsupported target type: {target_type}")

    new_df = df.copy()
    new_df[column] = result
    report["final_dtype"] = str(result.dtype)
    return new_df, report


# ---------------------------------------------------------------------------
# Missing value handling
# ---------------------------------------------------------------------------

def apply_missing_strategy(
    df: pd.DataFrame,
    column: str,
    strategy: str,
    fill_value: str | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Apply a missing value handling strategy to a single column."""
    if column not in df.columns:
        raise ProfilingError(f"Column '{column}' not found in DataFrame")

    series = df[column]
    missing_count_before = int(series.isna().sum())
    report: dict[str, Any] = {
        "column": column,
        "strategy": strategy,
        "missing_count_before": missing_count_before,
        "missing_count_after": 0,
        "rows_dropped": 0,
        "fill_value_used": None,
        "was_dropped": False,
    }

    new_df = df.copy()

    if strategy == "mean":
        if _semantic_type(series) != "numerical":
            raise ProfilingError(f"Column '{column}' is not numerical; cannot apply mean imputation")
        fill = float(series.mean(skipna=True))
        new_df[column] = series.fillna(fill)
        report["fill_value_used"] = fill
        report["missing_count_after"] = int(new_df[column].isna().sum())

    elif strategy == "median":
        if _semantic_type(series) != "numerical":
            raise ProfilingError(f"Column '{column}' is not numerical; cannot apply median imputation")
        fill = float(series.median(skipna=True))
        new_df[column] = series.fillna(fill)
        report["fill_value_used"] = fill
        report["missing_count_after"] = int(new_df[column].isna().sum())

    elif strategy in ("mode", "most_frequent"):
        valid = series.dropna()
        fill = valid.mode().iloc[0] if not valid.empty and not valid.mode().empty else ""
        new_df[column] = series.fillna(fill)
        report["fill_value_used"] = fill.item() if hasattr(fill, "item") else fill
        report["missing_count_after"] = int(new_df[column].isna().sum())

    elif strategy == "constant":
        if fill_value is None:
            fill_value = "missing"
        new_df[column] = series.fillna(fill_value)
        report["fill_value_used"] = fill_value
        report["missing_count_after"] = int(new_df[column].isna().sum())

    elif strategy == "drop_rows":
        # Drop rows where this column is missing
        before = len(new_df)
        new_df = new_df[new_df[column].notna()].reset_index(drop=True)
        after = len(new_df)
        report["rows_dropped"] = before - after
        report["missing_count_after"] = int(new_df[column].isna().sum())

    elif strategy == "drop_column":
        # This is handled at DataFrame level - just mark
        new_df = new_df.drop(columns=[column])
        report["was_dropped"] = True
        report["missing_count_after"] = 0

    else:
        raise ProfilingError(f"Unknown missing value strategy: {strategy}")

    return new_df, report


def apply_missing_strategies_per_column(
    df: pd.DataFrame,
    strategies: dict[str, str],
) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Apply different missing value strategies per column."""
    new_df = df.copy()
    reports: list[dict[str, Any]] = []

    for column, strategy in strategies.items():
        if strategy == "drop_column":
            # Drop column entirely
            if column in new_df.columns:
                new_df = new_df.drop(columns=[column])
                reports.append(
                    {
                        "column": column,
                        "strategy": "drop_column",
                        "missing_count_before": int(df[column].isna().sum()),
                        "missing_count_after": 0,
                        "was_dropped": True,
                    }
                )
            continue

        new_df, report = apply_missing_strategy(new_df, column, strategy)
        report["column"] = column
        reports.append(report)

    return new_df, reports


# ---------------------------------------------------------------------------
# Duplicate handling
# ---------------------------------------------------------------------------

def detect_duplicates(df: pd.DataFrame) -> dict[str, Any]:
    """Detect and report duplicate rows."""
    duplicate_mask = df.duplicated(keep="first")
    duplicate_count = int(duplicate_mask.sum())
    total_rows = len(df)
    unique_rows = total_rows - duplicate_count

    # Preview duplicate rows (first 20)
    duplicate_indices = [int(i) for i in df.index[duplicate_mask][:20]]
    preview_rows: list[dict[str, Any]] = []
    for idx in duplicate_indices:
        row = df.loc[idx]
        preview_rows.append(
            {
                "index": idx,
                "values": {
                    str(col): to_json_scalar(row[col]) for col in df.columns
                },
            }
        )

    return {
        "row_count": total_rows,
        "duplicate_rows": duplicate_count,
        "unique_rows": unique_rows,
        "duplicate_percentage": round(duplicate_count * 100 / max(total_rows, 1), 2),
        "keep": "first",
        "preview": preview_rows,
        "truncated": duplicate_count > len(preview_rows),
    }


def remove_duplicates(
    df: pd.DataFrame,
    keep: str = "first",
    subset: list[str] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Remove duplicate rows and return the cleaned DataFrame plus report.

    ``subset`` limits duplicate detection to the selected comparison columns.
    When it is ``None`` or empty, every column is compared (the default pandas
    behaviour). Selected columns are validated so a stale or mistyped column
    name fails with an explainable error instead of silently ignoring it.
    """
    if keep not in {"first", "last"}:
        raise ProfilingError("keep must be 'first' or 'last'")

    comparison_columns: list[str] | None = None
    if subset:
        comparison_columns = [str(column) for column in subset]
        missing = [column for column in comparison_columns if column not in df.columns]
        if missing:
            raise ProfilingError(f"Duplicate comparison column(s) not found: {', '.join(missing)}")
        # Preserve order while dropping accidental duplicates.
        comparison_columns = list(dict.fromkeys(comparison_columns))

    before = len(df)
    new_df = df.drop_duplicates(keep=keep, subset=comparison_columns).reset_index(drop=True)
    after = len(new_df)
    duplicate_count = before - after

    report: dict[str, Any] = {
        "row_count_before": before,
        "row_count_after": after,
        "rows_removed": duplicate_count,
        "duplicate_percentage": round(duplicate_count * 100 / max(before, 1), 2),
        "keep": keep,
        "subset": comparison_columns,
        "compared_columns": comparison_columns or list(df.columns.astype(str)),
    }

    return new_df, report


# ---------------------------------------------------------------------------
# Outlier detection and handling
# ---------------------------------------------------------------------------

def detect_outliers_iqr(
    df: pd.DataFrame,
    column: str,
    multiplier: float = 1.5,
) -> dict[str, Any]:
    """Detect outliers using the IQR method for a single column."""
    numeric = pd.to_numeric(df[column], errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
    if numeric.empty:
        return {
            "column": column,
            "method": "iqr",
            "multiplier": multiplier,
            "valid_count": 0,
            "outlier_count": 0,
            "outlier_percentage": 0,
            "lower_bound": None,
            "upper_bound": None,
        }

    q1 = float(numeric.quantile(0.25))
    q3 = float(numeric.quantile(0.75))
    iqr = q3 - q1
    lower = q1 - multiplier * iqr
    upper = q3 + multiplier * iqr

    mask = numeric.notna() & ((numeric < lower) | (numeric > upper))
    outlier_count = int(mask.sum())

    return {
        "column": column,
        "method": "iqr",
        "multiplier": multiplier,
        "valid_count": int(numeric.size),
        "outlier_count": outlier_count,
        "outlier_percentage": round(outlier_count * 100 / max(numeric.size, 1), 2),
        "lower_bound": lower,
        "upper_bound": upper,
        "q1": q1,
        "q3": q3,
    }


def detect_outliers_zscore(
    df: pd.DataFrame,
    column: str,
    threshold: float = 3.0,
) -> dict[str, Any]:
    """Detect outliers using the Z-score method for a single column."""
    numeric = pd.to_numeric(df[column], errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
    if numeric.empty:
        return {
            "column": column,
            "method": "zscore",
            "threshold": threshold,
            "valid_count": 0,
            "outlier_count": 0,
            "outlier_percentage": 0,
        }

    mean = float(numeric.mean())
    std = float(numeric.std(ddof=0))
    if not math.isfinite(std) or std == 0:
        return {
            "column": column,
            "method": "zscore",
            "threshold": threshold,
            "valid_count": int(numeric.size),
            "outlier_count": 0,
            "outlier_percentage": 0,
        }

    mask = numeric.notna() & ((numeric - mean).abs() > threshold * std)
    outlier_count = int(mask.sum())

    return {
        "column": column,
        "method": "zscore",
        "threshold": threshold,
        "valid_count": int(numeric.size),
        "outlier_count": outlier_count,
        "outlier_percentage": round(outlier_count * 100 / max(numeric.size, 1), 2),
        "mean": mean,
        "std": std,
    }


def handle_outliers_iqr(
    df: pd.DataFrame,
    column: str,
    multiplier: float = 1.5,
    handling: str = "none",
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Handle outliers using IQR method with the specified strategy."""
    if column not in df.columns:
        raise ProfilingError(f"Column '{column}' not found in DataFrame")

    series = df[column]
    numeric = pd.to_numeric(series, errors="coerce").replace([np.inf, -np.inf], np.nan)

    if handling == "none":
        report = detect_outliers_iqr(df, column, multiplier)
        new_df = df.copy()
        return new_df, report

    # Compute bounds
    q1 = float(numeric.dropna().quantile(0.25))
    q3 = float(numeric.dropna().quantile(0.75))
    iqr = q3 - q1
    lower = q1 - multiplier * iqr
    upper = q3 + multiplier * iqr

    new_df = df.copy()
    affected_mask = numeric.notna() & ((numeric < lower) | (numeric > upper))
    outlier_count = int(affected_mask.sum())
    affected = 0

    if handling == "remove_rows":
        new_df = new_df[~affected_mask].reset_index(drop=True)
        report = {
            "column": column,
            "method": "iqr",
            "multiplier": multiplier,
            "valid_count": int(numeric.size),
            "outlier_count": outlier_count,
            "outlier_percentage": round(outlier_count * 100 / max(numeric.size, 1), 2),
            "lower_bound": lower,
            "upper_bound": upper,
            "handling": "remove_rows",
            "rows_removed": outlier_count,
        }

    elif handling == "cap":
        new_df[column] = numeric.clip(lower=lower, upper=upper)
        # Count how many were actually changed
        before_capped = numeric.copy()
        new_numeric = pd.to_numeric(new_df[column], errors="coerce").replace([np.inf, -np.inf], np.nan)
        changed_mask = affected_mask & (new_numeric != before_capped)
        affected = int(changed_mask.sum())
        report = {
            "column": column,
            "method": "iqr",
            "multiplier": multiplier,
            "valid_count": int(numeric.size),
            "outlier_count": outlier_count,
            "outlier_percentage": round(outlier_count * 100 / max(numeric.size, 1), 2),
            "lower_bound": lower,
            "upper_bound": upper,
            "handling": "cap",
            "affected": affected,
        }

    elif handling == "median":
        median_val = float(numeric.median())
        new_df[column] = numeric.fillna(median_val)
        # Actually replace outliers with median
        new_df.loc[affected_mask, column] = median_val
        affected = int(affected_mask.sum())
        report = {
            "column": column,
            "method": "iqr",
            "multiplier": multiplier,
            "valid_count": int(numeric.size),
            "outlier_count": outlier_count,
            "outlier_percentage": round(outlier_count * 100 / max(numeric.size, 1), 2),
            "lower_bound": lower,
            "upper_bound": upper,
            "handling": "median",
            "affected": affected,
        }

    else:
        raise ProfilingError(f"Unknown outlier handling: {handling}")

    return new_df, report


def handle_outliers_zscore(
    df: pd.DataFrame,
    column: str,
    threshold: float = 3.0,
    handling: str = "none",
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Handle outliers using Z-score method with the specified strategy."""
    if column not in df.columns:
        raise ProfilingError(f"Column '{column}' not found in DataFrame")

    series = df[column]
    numeric = pd.to_numeric(series, errors="coerce").replace([np.inf, -np.inf], np.nan)

    if handling == "none":
        report = detect_outliers_zscore(df, column, threshold)
        new_df = df.copy()
        return new_df, report

    mean = float(numeric.mean())
    std = float(numeric.std(ddof=0))

    if not math.isfinite(std) or std == 0:
        report = {
            "column": column,
            "method": "zscore",
            "threshold": threshold,
            "valid_count": int(numeric.size),
            "outlier_count": 0,
            "outlier_percentage": 0,
        }
        new_df = df.copy()
        return new_df, report

    affected_mask = numeric.notna() & ((numeric - mean).abs() > threshold * std)
    outlier_count = int(affected_mask.sum())
    affected = 0

    new_df = df.copy()

    if handling == "remove_rows":
        new_df = new_df[~affected_mask].reset_index(drop=True)
        report = {
            "column": column,
            "method": "zscore",
            "threshold": threshold,
            "valid_count": int(numeric.size),
            "outlier_count": outlier_count,
            "outlier_percentage": round(outlier_count * 100 / max(numeric.size, 1), 2),
            "mean": mean,
            "std": std,
            "handling": "remove_rows",
            "rows_removed": outlier_count,
        }

    elif handling == "median":
        median_val = float(numeric.median())
        new_df.loc[affected_mask, column] = median_val
        affected = int(affected_mask.sum())
        report = {
            "column": column,
            "method": "zscore",
            "threshold": threshold,
            "valid_count": int(numeric.size),
            "outlier_count": outlier_count,
            "outlier_percentage": round(outlier_count * 100 / max(numeric.size, 1), 2),
            "mean": mean,
            "std": std,
            "handling": "median",
            "affected": affected,
        }

    elif handling == "cap":
        lower = mean - threshold * std
        upper = mean + threshold * std
        new_df[column] = numeric.clip(lower=lower, upper=upper)
        changed_mask = affected_mask & (pd.to_numeric(new_df[column], errors="coerce") != numeric)
        affected = int(changed_mask.sum())
        report = {
            "column": column,
            "method": "zscore",
            "threshold": threshold,
            "valid_count": int(numeric.size),
            "outlier_count": outlier_count,
            "outlier_percentage": round(outlier_count * 100 / max(numeric.size, 1), 2),
            "mean": mean,
            "std": std,
            "handling": "cap",
            "affected": affected,
        }

    else:
        raise ProfilingError(f"Unknown outlier handling: {handling}")

    return new_df, report


def handle_outliers_per_column(
    df: pd.DataFrame,
    columns: list[str],
    method: str = "iqr",
    threshold: float | None = None,
    handling: str = "none",
) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Handle outliers in multiple columns with specified method and strategy."""
    if threshold is None:
        threshold = 1.5 if method == "iqr" else 3.0

    if not math.isfinite(threshold) or threshold <= 0:
        raise ProfilingError("threshold must be a positive number")

    if method not in {"iqr", "zscore"}:
        raise ProfilingError("method must be 'iqr' or 'zscore'")

    if handling not in {"none", "remove_rows", "cap", "median"}:
        raise ProfilingError("handling must be 'none', 'remove_rows', 'cap', or 'median'")

    new_df = df.copy()
    reports: list[dict[str, Any]] = []

    for column in columns:
        if column not in new_df.columns:
            raise ProfilingError(f"Column '{column}' not found in DataFrame")

        series = new_df[column]
        numeric = pd.to_numeric(series, errors="coerce").replace([np.inf, -np.inf], np.nan)

        # Compute bounds
        if method == "iqr":
            q1 = float(numeric.dropna().quantile(0.25))
            q3 = float(numeric.dropna().quantile(0.75))
            iqr_val = q3 - q1
            lower = q1 - threshold * iqr_val
            upper = q3 + threshold * iqr_val
        else:  # zscore
            mean = float(numeric.mean())
            std = float(numeric.std(ddof=0))
            if not math.isfinite(std) or std == 0:
                reports.append(
                    {
                        "column": column,
                        "method": method,
                        "threshold": threshold,
                        "valid_count": int(numeric.size),
                        "outlier_count": 0,
                        "outlier_percentage": 0,
                        "handling": handling,
                    }
                )
                continue
            lower = mean - threshold * std
            upper = mean + threshold * std

        mask = numeric.notna() & ((numeric < lower) | (numeric > upper))
        outlier_count = int(mask.sum())
        affected = 0

        if handling == "none":
            report = {
                "column": column,
                "method": method,
                "threshold": threshold,
                "valid_count": int(numeric.size),
                "outlier_count": outlier_count,
                "outlier_percentage": round(outlier_count * 100 / max(numeric.size, 1), 2),
                "lower_bound": lower,
                "upper_bound": upper,
                "handling": handling,
            }
        elif handling == "remove_rows":
            new_df = new_df[~mask].reset_index(drop=True)
            report = {
                "column": column,
                "method": method,
                "threshold": threshold,
                "valid_count": int(numeric.size),
                "outlier_count": outlier_count,
                "outlier_percentage": round(outlier_count * 100 / max(numeric.size, 1), 2),
                "lower_bound": lower,
                "upper_bound": upper,
                "handling": handling,
                "rows_removed": outlier_count,
            }
        elif handling == "cap":
            new_df[column] = numeric.clip(lower=lower, upper=upper)
            # Count actual changes
            before = numeric.copy()
            new_numeric = pd.to_numeric(new_df[column], errors="coerce").replace([np.inf, -np.inf], np.nan)
            changed = mask & (new_numeric != before)
            affected = int(changed.sum())
            report = {
                "column": column,
                "method": method,
                "threshold": threshold,
                "valid_count": int(numeric.size),
                "outlier_count": outlier_count,
                "outlier_percentage": round(outlier_count * 100 / max(numeric.size, 1), 2),
                "lower_bound": lower,
                "upper_bound": upper,
                "handling": handling,
                "affected": affected,
            }
        elif handling == "median":
            median_val = float(numeric.median())
            new_df.loc[mask, column] = median_val
            affected = int(mask.sum())
            report = {
                "column": column,
                "method": method,
                "threshold": threshold,
                "valid_count": int(numeric.size),
                "outlier_count": outlier_count,
                "outlier_percentage": round(outlier_count * 100 / max(numeric.size, 1), 2),
                "lower_bound": lower,
                "upper_bound": upper,
                "handling": handling,
                "affected": affected,
            }

        reports.append(report)

    return new_df, reports


# ---------------------------------------------------------------------------
# Categorical encoding
# ---------------------------------------------------------------------------

class LabelEncoderMapping:
    """Stores fitted label encoder mappings for reproducibility."""

    def __init__(self, column: str, mapping: dict[str, int | str], reverse: dict[int | str, str | None] | None = None):
        self.column = column
        self.mapping = mapping  # value -> encoded value
        self.reverse = reverse or {v: k for k, v in mapping.items()}  # encoded value -> original value

    def transform(self, value: str | int | None) -> int | None:
        """Transform a single value using the fitted mapping."""
        if value is None:
            return None
        str_val = str(value)
        return self.mapping.get(str_val)

    def inverse_transform(self, encoded: int | str | None) -> str | int | None:
        """Reverse transformation using the fitted mapping."""
        if encoded is None:
            return None
        return self.reverse.get(encoded)

    def to_dict(self) -> dict[str, Any]:
        return {"column": self.column, "mapping": self.mapping, "reverse": self.reverse}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LabelEncoderMapping":
        return cls(column=data["column"], mapping=data["mapping"], reverse=data.get("reverse"))


def _safe_category_suffix(value: Any) -> str:
    """Build a readable, filesystem/column-safe suffix from a category value."""
    suffix = re.sub(r"[^0-9A-Za-z]+", "_", str(value)).strip("_")
    return suffix[:40] or "value"


def _unique_column_name(base: str, used: set[str]) -> str:
    """Return a column name that does not collide with existing/used names."""
    name = base[:200]
    counter = 2
    while name in used:
        name = f"{base[:190]}_{counter}"
        counter += 1
    used.add(name)
    return name


def apply_label_encoding(
    df: pd.DataFrame,
    column: str,
    target_column: str | None = None,
) -> tuple[pd.DataFrame, LabelEncoderMapping]:
    """Apply label encoding to a categorical column. Returns encoded df and fitted mapping."""
    if column not in df.columns:
        raise ProfilingError(f"Column '{column}' not found in DataFrame")
    if target_column is not None and column == target_column:
        raise ProfilingError(f"Refusing to encode target column '{column}' as a feature")

    series = df[column]
    # Handle NaN - fill with a sentinel then encode
    series_filled = series.fillna("__MISSING__")

    # Build mapping from sorted unique values
    unique_values = series_filled.unique()
    # Sort for deterministic ordering: put missing last
    sorted_values = sorted(
        [v for v in unique_values if str(v) != "__MISSING__"],
        key=lambda x: str(x).lower(),
    )
    if "__MISSING__" in unique_values:
        sorted_values.append("__MISSING__")

    mapping = {str(v): i for i, v in enumerate(sorted_values)}
    reverse = {i: str(v) for i, v in enumerate(sorted_values)}

    new_df = df.copy()
    new_df[column] = series_filled.map(mapping)

    mapping_obj = LabelEncoderMapping(column=column, mapping=mapping, reverse=reverse)
    return new_df, mapping_obj


def apply_onehot_encoding(
    df: pd.DataFrame,
    column: str,
    drop_first: bool = False,
    categories: list[Any] | None = None,
    target_column: str | None = None,
) -> tuple[pd.DataFrame, list[LabelEncoderMapping]]:
    """Apply one-hot encoding to a categorical column.

    Returns a DataFrame with the original column replaced by stable binary
    indicator columns plus fitted mappings. Columns are named
    ``<source_column>_<category>`` with non-alphanumeric characters replaced by
    underscores. Missing values receive a dedicated indicator column. When
    ``categories`` is supplied (for example from a previously fitted encoder),
    values that were not present at fit time produce all-zero indicators.
    """
    if column not in df.columns:
        raise ProfilingError(f"Column '{column}' not found in DataFrame")
    if target_column is not None and column == target_column:
        raise ProfilingError(f"Refusing to one-hot encode target column '{column}' as a feature")

    series = df[column]

    if categories is None:
        observed = [value for value in series.dropna().unique().tolist()]
        sorted_values = sorted(observed, key=lambda x: str(x).lower())
        include_missing = bool(series.isna().any())
    else:
        sorted_values = [value for value in categories if str(value) != "__MISSING__"]
        include_missing = bool(series.isna().any()) or any(str(value) == "__MISSING__" for value in categories)

    # Drop the original source column, then append binary indicators so the
    # unrelated columns keep their original order and values.
    new_df = df.drop(columns=[column])
    used = {str(existing) for existing in new_df.columns}
    mappings: list[LabelEncoderMapping] = []
    generated: list[tuple[str, Any]] = []

    for value in sorted_values:
        col_name = _unique_column_name(f"{column}_{_safe_category_suffix(value)}", used)
        new_df[col_name] = (series.notna() & (series == value)).astype(int)
        generated.append((col_name, value))

    if include_missing:
        col_name = _unique_column_name(f"{column}_missing", used)
        new_df[col_name] = series.isna().astype(int)
        generated.append((col_name, "__MISSING__"))

    for col_name, value in generated:
        mapping = {"1": str(value), "0": "other"}
        reverse = {1: str(value), 0: "other"}
        mappings.append(LabelEncoderMapping(column=col_name, mapping=mapping, reverse=reverse))

    if drop_first and generated:
        first_col = generated[0][0]
        new_df = new_df.drop(columns=[first_col])
        mappings = [m for m in mappings if m.column != first_col]

    return new_df, mappings


def apply_ordinal_encoding(
    df: pd.DataFrame,
    column: str,
    order: list[str] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Apply ordinal encoding to a categorical column with explicit ordering.

    Returns encoded df and fitted parameters (order used).
    """
    if column not in df.columns:
        raise ProfilingError(f"Column '{column}' not found in DataFrame")

    series = df[column]

    if order is None:
        # Determine order from data: most frequent first, then alphabetical
        value_counts = series.value_counts(dropna=False)
        order = list(value_counts.index)

    # Build mapping
    mapping = {str(v): i for i, v in enumerate(order)}

    new_df = df.copy()
    # Handle NaN - assign -1 or last index
    new_df[column] = series.map(lambda v: mapping.get(str(v)) if v is not None else -1)

    params = {"column": column, "order": order, "mapping": mapping}
    return new_df, params


def apply_encoding_per_column(
    df: pd.DataFrame,
    columns: list[str],
    encoding_type: str = "label",
    orders: dict[str, list[str]] | None = None,
    drop_first: bool = False,
    target_column: str | None = None,
) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Apply encoding to multiple columns."""
    new_df = df.copy()
    reports: list[dict[str, Any]] = []

    for column in columns:
        if column not in new_df.columns:
            raise ProfilingError(f"Column '{column}' not found in DataFrame")

        if encoding_type == "label":
            new_df, mapping = apply_label_encoding(new_df, column, target_column=target_column)
            reports.append(
                {
                    "column": column,
                    "encoding_type": "label",
                    "mapping": mapping.mapping,
                    "mapping_obj": mapping.to_dict(),
                }
            )
        elif encoding_type == "onehot":
            new_df, mappings = apply_onehot_encoding(
                new_df, column, drop_first=drop_first, target_column=target_column
            )
            # Replace column with encoded columns already done
            reports.append(
                {
                    "column": column,
                    "encoding_type": "onehot",
                    "new_columns": [m.column for m in mappings],
                    "mapping_objs": [m.to_dict() for m in mappings],
                }
            )
        elif encoding_type == "ordinal":
            if target_column is not None and column == target_column:
                raise ProfilingError(f"Refusing to encode target column '{column}' as a feature")
            order = orders.get(column) if orders else None
            new_df, params = apply_ordinal_encoding(new_df, column, order=order)
            reports.append(
                {
                    "column": column,
                    "encoding_type": "ordinal",
                    "order": params["order"],
                    "mapping": params["mapping"],
                }
            )
        else:
            raise ProfilingError(f"Unknown encoding type: {encoding_type}")

    return new_df, reports


# ---------------------------------------------------------------------------
# Feature scaling and normalization
# ---------------------------------------------------------------------------

class ScalerState:
    """Stores fitted scaler parameters for reproducibility."""

    def __init__(
        self,
        scaler_type: str,
        mean: float | None = None,
        scale: float | None = None,
        min_val: float | None = None,
        max_val: float | None = None,
        data_range: float | None = None,
        feature_range: tuple[float, float] | None = None,
    ):
        self.scaler_type = scaler_type
        self.mean = mean
        self.scale = scale
        self.min_val = min_val
        self.max_val = max_val
        self.data_range = data_range
        self.feature_range = feature_range

    def to_dict(self) -> dict[str, Any]:
        return {
            "scaler_type": self.scaler_type,
            "mean": self.mean,
            "scale": self.scale,
            "min_val": self.min_val,
            "max_val": self.max_val,
            "data_range": self.data_range,
            "feature_range": self.feature_range,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ScalerState":
        return cls(
            scaler_type=data["scaler_type"],
            mean=data.get("mean"),
            scale=data.get("scale"),
            min_val=data.get("min_val"),
            max_val=data.get("max_val"),
            data_range=data.get("data_range"),
            feature_range=data.get("feature_range"),
        )


def compute_scaler_params(
    series: pd.Series,
    scaler_type: str,
) -> ScalerState:
    """Compute scaler parameters from a numeric series."""
    numeric = pd.to_numeric(series, errors="coerce").dropna()

    if numeric.empty:
        return ScalerState(scaler_type=scaler_type, mean=None, scale=None, min_val=None, max_val=None)

    if scaler_type == "standard":
        mean = float(numeric.mean())
        scale = float(numeric.std(ddof=0)) if numeric.size > 1 else 1.0
        return ScalerState(scaler_type="standard", mean=mean, scale=scale)

    elif scaler_type == "minmax":
        min_val = float(numeric.min())
        max_val = float(numeric.max())
        data_range = max_val - min_val if max_val > min_val else 1.0
        # Standard feature range is (0, 1)
        return ScalerState(
            scaler_type="minmax",
            min_val=min_val,
            max_val=max_val,
            data_range=data_range,
        )

    elif scaler_type == "robust":
        min_val = float(numeric.quantile(0.25))
        max_val = float(numeric.quantile(0.75))
        iqr = max_val - min_val
        scale = iqr if iqr > 0 else 1.0
        median = float(numeric.median())
        return ScalerState(
            scaler_type="robust",
            mean=median,
            scale=scale,
            min_val=min_val,
            max_val=max_val,
        )

    elif scaler_type == "maxabs":
        abs_max = float(numeric.abs().max())
        return ScalerState(scaler_type="maxabs", min_val=-abs_max, max_val=abs_max)

    elif scaler_type == "normalize":
        # Column-wise L2 normalisation: divide each value by the Euclidean
        # norm of the column so the fitted column has unit length. This keeps
        # the per-column architecture used by every other scaler while still
        # giving a deterministic, reusable transform.
        norm = float(np.sqrt((numeric.astype(float) ** 2).sum()))
        scale = norm if norm > 0 else 1.0
        return ScalerState(scaler_type="normalize", scale=scale, data_range=norm)

    else:
        raise ProfilingError(f"Unknown scaler type: {scaler_type}")


def apply_scaler_transform(
    series: pd.Series,
    state: ScalerState,
    feature_range: tuple[float, float] | None = None,
) -> pd.Series:
    """Apply a fitted scaler transformation to a series."""
    numeric = pd.to_numeric(series, errors="coerce")

    if state.scaler_type == "standard":
        if state.scale == 0 or state.scale is None:
            return numeric.fillna(0)
        result = (numeric - state.mean) / state.scale
        if feature_range:
            # Scale to feature_range
            min_f, max_f = feature_range
            result = result * (max_f - min_f) / 2 + (max_f + min_f) / 2
        return result

    elif state.scaler_type == "minmax":
        if state.data_range == 0 or state.data_range is None:
            return numeric.fillna(0.5)
        result = (numeric - state.min_val) / state.data_range
        if feature_range:
            min_f, max_f = feature_range
            result = result * (max_f - min_f) + min_f
        return result

    elif state.scaler_type == "robust":
        if state.scale == 0 or state.scale is None:
            return numeric.fillna(0)
        result = (numeric - state.mean) / state.scale
        if feature_range:
            min_f, max_f = feature_range
            result = result * (max_f - min_f) / 2 + (max_f + min_f) / 2
        return result

    elif state.scaler_type == "maxabs":
        if state.max_val == 0 or state.max_val is None:
            return numeric.fillna(0)
        result = numeric / state.max_val
        if feature_range:
            min_f, max_f = feature_range
            result = result * (max_f - min_f) / 2 + (max_f + min_f) / 2
        return result

    elif state.scaler_type == "normalize":
        if state.scale == 0 or state.scale is None:
            return numeric.fillna(0)
        return numeric / state.scale

    else:
        return numeric.fillna(0)


def apply_scaling_per_column(
    df: pd.DataFrame,
    columns: list[str],
    scaler_type: str,
    feature_range: tuple[float, float] | None = None,
) -> tuple[pd.DataFrame, list[ScalerState]]:
    """Apply scaling to multiple numerical columns."""
    new_df = df.copy()
    states: list[ScalerState] = []

    for column in columns:
        if column not in new_df.columns:
            raise ProfilingError(f"Column '{column}' not found in DataFrame")

        series = new_df[column]
        state = compute_scaler_params(series, scaler_type)
        states.append(state)
        new_df[column] = apply_scaler_transform(series, state, feature_range=feature_range)

    return new_df, states


# ---------------------------------------------------------------------------
# Feature cleaning
# ---------------------------------------------------------------------------

def clean_feature_drop_column(df: pd.DataFrame, column: str) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Drop a single column from the DataFrame."""
    if column not in df.columns:
        raise ProfilingError(f"Column '{column}' not found in DataFrame")

    new_df = df.drop(columns=[column])
    return new_df, {
        "column": column,
        "action": "drop",
        "remaining_columns": list(new_df.columns),
    }


def clean_feature_remove_constant(df: pd.DataFrame) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Remove all constant columns (columns with only one unique value)."""
    constant_cols: list[dict[str, Any]] = []
    new_df = df.copy()

    for column in df.columns:
        series = df[column]
        # A column is constant if it has <= 1 unique non-NaN value
        non_na = series.dropna()
        if len(non_na) > 0 and non_na.nunique() <= 1:
            new_df = new_df.drop(columns=[column])
            constant_cols.append(
                {
                    "column": column,
                    "unique_value": str(non_na.iloc[0]) if len(non_na) else "empty",
                    "action": "removed",
                }
            )

    return new_df, constant_cols


def clean_feature_remove_duplicate_columns(df: pd.DataFrame) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Remove duplicate columns (columns with identical values)."""
    seen: dict[str, list[str]] = {}
    duplicate_cols: list[dict[str, Any]] = []
    new_df = df.copy()

    for column in df.columns:
        # Create a hashable representation of the column
        series = df[column]
        # Convert to tuple of values (handle NaN)
        vals = tuple(
            str(v) if not pd.isna(v) else "NA" for v in series.tolist()
        )
        if vals in seen:
            duplicate_cols.append(
                {
                    "column": column,
                    "original": seen[vals],
                    "action": "removed_as_duplicate",
                }
            )
            new_df = new_df.drop(columns=[column])
        else:
            seen[vals] = column

    return new_df, duplicate_cols


def clean_feature_rename_column(df: pd.DataFrame, old_name: str, new_name: str) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Rename a column."""
    if old_name not in df.columns:
        raise ProfilingError(f"Column '{old_name}' not found in DataFrame")
    if new_name in df.columns:
        raise ProfilingError(f"Column '{new_name}' already exists in DataFrame")

    new_df = df.rename(columns={old_name: new_name})
    return new_df, {
        "old_name": old_name,
        "new_name": new_name,
        "action": "rename",
    }


def clean_feature_trim_whitespace(df: pd.DataFrame, column: str) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Remove leading/trailing whitespace from text column."""
    if column not in df.columns:
        raise ProfilingError(f"Column '{column}' not found in DataFrame")

    series = df[column]
    if not is_object_dtype(series) and not is_string_dtype(series):
        raise ProfilingError(f"Column '{column}' is not a text type; cannot trim whitespace")

    new_df = df.copy()
    new_df[column] = series.str.strip()

    return new_df, {
        "column": column,
        "action": "trim_whitespace",
        "affected_rows": int((series != new_df[column]).sum()),
    }


def clean_feature_normalize_categorical(
    df: pd.DataFrame,
    column: str,
    replacements: dict[str, str] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Normalize inconsistent categorical text values."""
    if column not in df.columns:
        raise ProfilingError(f"Column '{column}' not found in DataFrame")

    series = df[column]
    if not is_object_dtype(series) and not is_string_dtype(series):
        raise ProfilingError(f"Column '{column}' is not a text type; cannot normalize")

    new_df = df.copy()
    new_series = series.copy()

    if replacements:
        for old, new in replacements.items():
            new_series = new_series.replace(old, new)

    # Also handle common inconsistencies
    # Capitalize first letter, lower the rest for text values
    new_series = new_series.apply(
        lambda x: x.capitalize() if isinstance(x, str) and len(x) > 0 else x
    )

    new_df[column] = new_series

    return new_df, {
        "column": column,
        "action": "normalize_categorical",
        "replacements_applied": replacements or {},
    }


def clean_feature_per_column(
    df: pd.DataFrame,
    operation: str,
    column: str,
    **params: Any,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Apply a single feature cleaning operation to a column."""
    if operation == "drop_column":
        return clean_feature_drop_column(df, column)
    elif operation == "remove_constant":
        new_df, constant_cols = clean_feature_remove_constant(df)
        # Return info about whether the specified column was removed
        removed = column in [c["column"] for c in constant_cols]
        return new_df, {
            "column": column,
            "action": "remove_constant",
            "was_removed": removed,
            "removed_columns": [c["column"] for c in constant_cols],
        }
    elif operation == "remove_duplicate_columns":
        new_df, dup_cols = clean_feature_remove_duplicate_columns(df)
        return new_df, {
            "column": column,
            "action": "remove_duplicate_columns",
            "was_removed": column in [c["column"] for c in dup_cols],
            "removed_columns": [c["column"] for c in dup_cols],
        }
    elif operation == "rename":
        new_name = params.get("new_name", "")
        return clean_feature_rename_column(df, column, new_name)
    elif operation == "trim_whitespace":
        return clean_feature_trim_whitespace(df, column)
    elif operation == "normalize_categorical":
        replacements = params.get("replacements", None)
        return clean_feature_normalize_categorical(df, column, replacements=replacements)
    else:
        raise ProfilingError(f"Unknown cleaning operation: {operation}")


# ---------------------------------------------------------------------------
# Pipeline management
# ---------------------------------------------------------------------------

class PreprocessingStep:
    """Represents a single preprocessing step in a pipeline."""

    def __init__(
        self,
        step_id: str,
        operation: str,
        column: str | list[str] | None = None,
        parameters: dict[str, Any] | None = None,
        enabled: bool = True,
    ):
        self.step_id = step_id
        self.operation = operation
        self.column = column
        self.parameters = parameters or {}
        self.enabled = enabled

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_id": self.step_id,
            "operation": self.operation,
            "column": self.column,
            "parameters": self.parameters,
            "enabled": self.enabled,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PreprocessingStep":
        return cls(
            step_id=data["step_id"],
            operation=data["operation"],
            column=data.get("column"),
            parameters=data.get("parameters", {}),
            enabled=data.get("enabled", True),
        )


class PreprocessingPipeline:
    """Manages a reorderable sequence of preprocessing steps."""

    def __init__(
        self,
        steps: list[PreprocessingStep] | None = None,
        target_column: str | None = None,
    ):
        self.steps: list[PreprocessingStep] = steps or []
        self.target_column = target_column
        self._step_index: dict[str, int] = {step.step_id: i for i, step in enumerate(self.steps)}

    def add_step(
        self,
        operation: str,
        column: str | list[str] | None = None,
        parameters: dict[str, Any] | None = None,
        step_id: str | None = None,
    ) -> PreprocessingStep:
        """Add a new step to the pipeline."""
        if step_id is None:
            step_id = f"step_{len(self.steps) + 1}"
        # Check for duplicate step_id
        if step_id in self._step_index:
            raise ValueError(f"Step ID '{step_id}' already exists")

        step = PreprocessingStep(step_id=step_id, operation=operation, column=column, parameters=parameters)
        self.steps.append(step)
        self._step_index[step_id] = len(self.steps) - 1
        return step

    def remove_step(self, step_id: str) -> bool:
        """Remove a step from the pipeline."""
        if step_id not in self._step_index:
            return False

        index = self._step_index.pop(step_id)
        self.steps.pop(index)
        # Reindex
        for i, step in enumerate(self.steps):
            self._step_index[step.step_id] = i
        return True

    def reorder_step(self, step_id: str, new_position: int) -> bool:
        """Reorder a step to a new position."""
        if step_id not in self._step_index:
            return False
        if new_position < 0 or new_position >= len(self.steps):
            return False

        current_pos = self._step_index[step_id]
        if current_pos == new_position:
            return True

        step = self.steps.pop(current_pos)
        self.steps.insert(new_position, step)
        # Reindex
        for i, s in enumerate(self.steps):
            self._step_index[s.step_id] = i
        return True

    def get_step(self, step_id: str) -> PreprocessingStep | None:
        """Get a step by ID."""
        if step_id in self._step_index:
            return self.steps[self._step_index[step_id]]
        return None

    def set_step_enabled(self, step_id: str, enabled: bool) -> bool:
        """Enable or disable a step."""
        if step_id not in self._step_index:
            return False
        self.steps[self._step_index[step_id]].enabled = enabled
        return True

    def to_dict(self) -> dict[str, Any]:
        return {
            "steps": [step.to_dict() for step in self.steps],
            "step_count": len(self.steps),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PreprocessingPipeline":
        steps = [PreprocessingStep.from_dict(s) for s in data.get("steps", [])]
        return cls(steps=steps, target_column=data.get("target_column"))

    def execute(
        self,
        df: pd.DataFrame,
        feedback: bool = True,
    ) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
        """Execute all steps in order, returning the transformed DataFrame and step results."""
        new_df = df.copy()
        results: list[dict[str, Any]] = []

        for step in self.steps:
            if not step.enabled:
                continue

            try:
                if step.operation == "convert_type":
                    target_type = step.parameters.get("target_type", "string")
                    new_df, report = convert_column_type(new_df, step.column, target_type)

                elif step.operation == "impute_missing":
                    strategy = step.parameters.get("strategy", "median")
                    col = step.column if isinstance(step.column, str) else step.column[0]
                    new_df, report = apply_missing_strategy(new_df, col, strategy)

                elif step.operation == "remove_duplicates":
                    keep = step.parameters.get("keep", "first")
                    subset = step.parameters.get("subset")
                    if isinstance(subset, str):
                        subset = [subset]
                    new_df, report = remove_duplicates(new_df, keep=keep, subset=subset)

                elif step.operation == "detect_outliers":
                    # This is detection only; handling is a separate step
                    method = step.parameters.get("method", "iqr")
                    columns = _step_columns(step.column)
                    threshold = step.parameters.get("threshold", 1.5 if method == "iqr" else 3.0)
                    new_df, report = handle_outliers_per_column(
                        new_df, columns, method=method, threshold=threshold, handling="none"
                    )

                elif step.operation == "handle_outliers":
                    method = step.parameters.get("method", "iqr")
                    handling = step.parameters.get("handling", "none")
                    columns = _step_columns(step.column)
                    threshold = step.parameters.get("threshold", 1.5 if method == "iqr" else 3.0)
                    new_df, report = handle_outliers_per_column(
                        new_df, columns, method=method, threshold=threshold, handling=handling
                    )

                elif step.operation == "label_encode":
                    columns = _step_columns(step.column)
                    new_df, report = apply_encoding_per_column(
                        new_df, columns, encoding_type="label", target_column=self.target_column
                    )

                elif step.operation == "onehot_encode":
                    drop_first = step.parameters.get("drop_first", False)
                    columns = _step_columns(step.column)
                    new_df, report = apply_encoding_per_column(
                        new_df,
                        columns,
                        encoding_type="onehot",
                        drop_first=drop_first,
                        target_column=self.target_column,
                    )

                elif step.operation == "ordinal_encode":
                    order = step.parameters.get("order", None)
                    orders = step.parameters.get("orders")
                    columns = _step_columns(step.column)
                    if orders is None and isinstance(order, dict):
                        orders = order
                    if orders is None and order is not None:
                        orders = {column: order for column in columns}
                    new_df, report = apply_encoding_per_column(
                        new_df,
                        columns,
                        encoding_type="ordinal",
                        orders=orders,
                        target_column=self.target_column,
                    )

                elif step.operation == "scale":
                    scaler_type = step.parameters.get("scaler_type", "standard")
                    feature_range = step.parameters.get("feature_range")
                    if feature_range is not None:
                        feature_range = (float(feature_range[0]), float(feature_range[1]))
                    columns = _step_columns(step.column)
                    new_df, report = apply_scaling_per_column(
                        new_df, columns, scaler_type, feature_range=feature_range
                    )

                elif step.operation == "type_convert":
                    target_type = step.parameters.get("target_type", "float")
                    col = step.column if isinstance(step.column, str) else step.column[0]
                    new_df, report = convert_column_type(new_df, col, target_type)

                elif step.operation == "drop_column":
                    new_df, report = clean_feature_drop_column(new_df, step.column)

                elif step.operation == "trim_whitespace":
                    columns = _step_columns(step.column)
                    reports = []
                    for column in columns:
                        new_df, column_report = clean_feature_trim_whitespace(new_df, column)
                        reports.append(column_report)
                    report = reports if len(reports) != 1 else reports[0]

                elif step.operation == "normalize_categorical":
                    replacements = step.parameters.get("replacements", None)
                    columns = _step_columns(step.column)
                    reports = []
                    for column in columns:
                        new_df, column_report = clean_feature_normalize_categorical(
                            new_df, column, replacements=replacements
                        )
                        reports.append(column_report)
                    report = reports if len(reports) != 1 else reports[0]

                elif step.operation == "remove_constant_cols":
                    new_df, report = clean_feature_remove_constant(new_df)

                elif step.operation == "remove_duplicate_cols":
                    new_df, report = clean_feature_remove_duplicate_columns(new_df)

                elif step.operation == "rename_column":
                    new_name = step.parameters.get("new_name", "")
                    new_df, report = clean_feature_rename_column(new_df, step.column, new_name)

                else:
                    raise ProfilingError(f"Unknown operation: {step.operation}")

                if feedback:
                    # Reports are persisted in JSON columns and returned by the
                    # API, so convert fitted encoder/scaler objects to plain
                    # dict/list/scalar values at the boundary.
                    results.append(
                        {
                            "step_id": step.step_id,
                            "operation": step.operation,
                            "column": step.column,
                            "report": _json_safe(report),
                        }
                    )

            except Exception as exc:
                raise ProfilingError(f"Step {step.operation} failed: {exc}") from exc

        return new_df, results


# ---------------------------------------------------------------------------
# Configuration and artifact management
# ---------------------------------------------------------------------------

class PreprocessingConfig:
    """Represents a complete preprocessing configuration with metadata."""

    def __init__(
        self,
        name: str,
        description: str | None = None,
        target_column: str | None = None,
        steps: list[PreprocessingStep] | None = None,
        created_by: str | None = None,
        tags: list[str] | None = None,
    ):
        self.name = name
        self.description = description or ""
        self.target_column = target_column
        self.steps = steps or []
        self.created_by = created_by
        self.tags = tags or []
        self.created_at: str | None = None  # set at save time
        self.updated_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "target_column": self.target_column,
            "steps": [step.to_dict() for step in self.steps],
            "created_by": self.created_by,
            "tags": self.tags,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PreprocessingConfig":
        steps = [PreprocessingStep.from_dict(s) for s in data.get("steps", [])]
        config = cls(
            name=data["name"],
            description=data.get("description", ""),
            target_column=data.get("target_column"),
            steps=steps,
            created_by=data.get("created_by"),
            tags=data.get("tags", []),
        )
        config.created_at = data.get("created_at")
        config.updated_at = data.get("updated_at")
        return config


class PreprocessingHistoryEntry:
    """Represents a single entry in the preprocessing history."""

    def __init__(
        self,
        config: PreprocessingConfig,
        df_row_count_before: int,
        df_row_count_after: int,
        df_column_count_before: int,
        df_column_count_after: int,
        executed_by: str,
        notes: str | None = None,
    ):
        self.config = config
        self.df_row_count_before = df_row_count_before
        self.df_row_count_after = df_row_count_after
        self.df_column_count_before = df_column_count_before
        self.df_column_count_after = df_column_count_after
        self.executed_by = executed_by
        self.notes = notes
        self.timestamp: str | None = None  # set at save time

    def to_dict(self) -> dict[str, Any]:
        return {
            "config": self.config.to_dict(),
            "df_row_count_before": self.df_row_count_before,
            "df_row_count_after": self.df_row_count_after,
            "df_column_count_before": self.df_column_count_before,
            "df_column_count_after": self.df_column_count_after,
            "executed_by": self.executed_by,
            "notes": self.notes,
            "timestamp": self.timestamp,
        }


# ---------------------------------------------------------------------------
# Main preprocessing service class
# ---------------------------------------------------------------------------

class PreprocessingService:
    """High-level service that orchestrates all preprocessing operations."""

    def __init__(self):
        pass

    # --- Profiling ---

    def profile_dataset(self, df: pd.DataFrame) -> dict[str, Any]:
        """Generate a complete quality profile for a dataset."""
        return build_profile(df)

    def profile_missing_values(self, df: pd.DataFrame, columns: list[str] | None = None) -> dict[str, Any]:
        """Analyze missing values per column."""
        return missing_analysis(df, columns)

    def profile_duplicates(self, df: pd.DataFrame, columns: list[str] | None = None, keep: str = "first") -> dict[str, Any]:
        """Analyze duplicate rows."""
        return duplicate_analysis(df, columns, keep=keep)

    def profile_outliers(
        self,
        df: pd.DataFrame,
        columns: list[str],
        method: str = "iqr",
        threshold: float | None = None,
    ) -> dict[str, Any]:
        """Analyze outliers in specified columns."""
        return outlier_analysis(df, columns, method=method, threshold=threshold, handling="none")

    # --- Operations ---

    def handle_missing_values(
        self,
        df: pd.DataFrame,
        strategies: dict[str, str],
    ) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
        """Apply missing value strategies per column."""
        return apply_missing_strategies_per_column(df, strategies)

    def remove_duplicate_rows(self, df: pd.DataFrame, keep: str = "first") -> tuple[pd.DataFrame, dict[str, Any]]:
        """Remove duplicate rows."""
        return remove_duplicates(df, keep=keep)

    def handle_outliers(
        self,
        df: pd.DataFrame,
        columns: list[str],
        method: str = "iqr",
        threshold: float | None = None,
        handling: str = "none",
    ) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
        """Handle outliers in specified columns."""
        return handle_outliers_per_column(df, columns, method=method, threshold=threshold, handling=handling)

    def encode_categorical(
        self,
        df: pd.DataFrame,
        columns: list[str],
        encoding_type: str = "label",
        orders: dict[str, list[str]] | None = None,
        drop_first: bool = False,
    ) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
        """Encode categorical columns."""
        return apply_encoding_per_column(df, columns, encoding_type=encoding_type, orders=orders, drop_first=drop_first)

    def scale_features(
        self,
        df: pd.DataFrame,
        columns: list[str],
        scaler_type: str = "standard",
        feature_range: tuple[float, float] | None = None,
    ) -> tuple[pd.DataFrame, list[ScalerState]]:
        """Scale numerical features."""
        return apply_scaling_per_column(df, columns, scaler_type, feature_range=feature_range)

    def convert_type(
        self,
        df: pd.DataFrame,
        column: str,
        target_type: str,
    ) -> tuple[pd.DataFrame, dict[str, Any]]:
        """Convert a column to a different data type."""
        return convert_column_type(df, column, target_type)

    def clean_feature(
        self,
        df: pd.DataFrame,
        operation: str,
        column: str,
        **params: Any,
    ) -> tuple[pd.DataFrame, dict[str, Any]]:
        """Apply a feature cleaning operation."""
        return clean_feature_per_column(df, operation, column, **params)

    # --- Pipeline ---

    def create_pipeline(self, name: str) -> PreprocessingPipeline:
        """Create a new preprocessing pipeline."""
        return PreprocessingPipeline()

    def add_pipeline_step(self, pipeline: PreprocessingPipeline, operation: str, column: str | list[str] | None = None, parameters: dict[str, Any] | None = None, step_id: str | None = None) -> PreprocessingStep:
        """Add a step to a pipeline."""
        return pipeline.add_step(operation, column, parameters, step_id)

    def remove_pipeline_step(self, pipeline: PreprocessingPipeline, step_id: str) -> bool:
        """Remove a step from a pipeline."""
        return pipeline.remove_step(step_id)

    def reorder_pipeline_step(self, pipeline: PreprocessingPipeline, step_id: str, new_position: int) -> bool:
        """Reorder a step in a pipeline."""
        return pipeline.reorder_step(step_id, new_position)

    def execute_pipeline(self, pipeline: PreprocessingPipeline, df: pd.DataFrame, feedback: bool = True) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
        """Execute all steps in a pipeline."""
        return pipeline.execute(df, feedback=feedback)

    def save_pipeline_config(self, pipeline: PreprocessingPipeline) -> dict[str, Any]:
        """Serialize a pipeline configuration."""
        return pipeline.to_dict()

    def load_pipeline_config(self, config_dict: dict[str, Any]) -> PreprocessingPipeline:
        """Load a pipeline from a serialized configuration."""
        return PreprocessingPipeline.from_dict(config_dict)

    # --- History ---

    def record_history_entry(
        self,
        config: PreprocessingConfig,
        df_before: pd.DataFrame,
        df_after: pd.DataFrame,
        executed_by: str,
        notes: str | None = None,
    ) -> PreprocessingHistoryEntry:
        """Record a preprocessing history entry."""
        return PreprocessingHistoryEntry(
            config=config,
            df_row_count_before=len(df_before),
            df_row_count_after=len(df_after),
            df_column_count_before=len(df_before.columns),
            df_column_count_after=len(df_after.columns),
            executed_by=executed_by,
            notes=notes,
        )

    def build_config_from_steps(self, steps: list[PreprocessingStep], target_column: str | None = None) -> PreprocessingConfig:
        """Build a PreprocessingConfig from a list of steps."""
        return PreprocessingConfig(
            name=f"Preprocessing pipeline - {len(steps)} steps",
            description="Automatically generated from pipeline steps",
            target_column=target_column,
            steps=steps,
        )
