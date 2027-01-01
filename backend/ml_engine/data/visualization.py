"""Read-only visualization calculations for user-owned CSV datasets.

This module intentionally contains no FastAPI or database logic. It receives a
DataFrame and a validated chart request and returns JSON-safe chart data plus
summary information. Statistical choices (missing-value exclusion, category
combining, sampling, whisker rules) are reported in the response warnings so a
chart never silently changes their interpretation.
"""

from __future__ import annotations

import math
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

SUPPORTED_CHARTS = ("bar", "pie", "histogram", "scatter", "line", "box", "heatmap")
AGGREGATIONS = ("count", "sum", "mean", "min", "max")
MAX_CATEGORIES = 12
MAX_SCATTER_POINTS = 5000
MAX_SCATTER_GROUPS = 12
MAX_LINE_POINTS = 5000
MAX_HEATMAP_COLUMNS = 8
MAX_BOX_GROUPS = 12
MAX_OUTLIERS_PER_GROUP = 100
MAX_SAMPLE_VALUES = 5
MAX_NUMERIC_CATEGORIES = 20
DATE_PARSE_SAMPLE = 200
DATE_PARSE_RATIO = 0.85
BOOLEAN_TEXT_VALUES = {"true", "false", "yes", "no", "t", "f", "y", "n", "0", "1"}

AGGREGATION_LABELS = {
    "count": "Count",
    "sum": "Sum",
    "mean": "Average",
    "min": "Minimum",
    "max": "Maximum",
}


class VisualizationConfigError(ValueError):
    """Raised when a chart request is incompatible with the dataset."""


def _text(value: Any) -> str | None:
    if pd.isna(value):
        return None
    if isinstance(value, pd.Timestamp):
        value = value.isoformat()
    text = str(value).strip()
    if not text:
        return None
    return text[:80] + ("…" if len(text) > 80 else "")


def _category_text(value: Any) -> str:
    text = _text(value)
    return text if text is not None else "(missing)"


def _has_date_signal(values: pd.Series) -> bool:
    text = values.astype(str).str.strip()
    if not len(text):
        return False
    has_digit = text.str.contains(r"\d", regex=True).mean() >= DATE_PARSE_RATIO
    has_separator = text.str.contains(r"[-/:]", regex=True).mean() >= DATE_PARSE_RATIO
    has_month_name = text.str.contains(r"[A-Za-z]{3}", regex=True).mean() >= DATE_PARSE_RATIO
    return bool(has_digit and (has_separator or has_month_name))


def _detect_semantic_type(series: pd.Series) -> str:
    if is_bool_dtype(series):
        return "boolean"
    if is_datetime64_any_dtype(series):
        return "datetime"
    if is_numeric_dtype(series):
        return "numerical"
    if is_string_dtype(series) or is_object_dtype(series):
        non_null = series.dropna().astype(str).str.strip()
        if not len(non_null):
            return "categorical"
        lowered = non_null.str.lower()
        unique_text = set(lowered.unique())
        if len(unique_text) <= 2 and lowered.isin(BOOLEAN_TEXT_VALUES).mean() >= 0.95:
            return "boolean"
        sample = non_null.head(DATE_PARSE_SAMPLE)
        parsed = pd.to_datetime(sample, errors="coerce", format="mixed")
        if parsed.notna().mean() >= DATE_PARSE_RATIO and _has_date_signal(sample):
            return "datetime"
        return "categorical"
    return "other"


def prepare_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Return a shallow copy with stable string column names and no duplicates."""
    prepared = frame.copy(deep=False)
    columns = [str(column) for column in prepared.columns]
    if len(set(columns)) != len(columns):
        raise VisualizationConfigError(
            "This dataset contains duplicate column names. Rename the duplicate columns before visualizing it."
        )
    prepared.columns = columns
    return prepared


def profile_columns(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """Describe column types and values for chart configuration."""
    prepared = prepare_frame(frame)
    profiles: list[dict[str, Any]] = []
    for name in prepared.columns:
        series = prepared[name]
        semantic_type = _detect_semantic_type(series)
        non_null = series.dropna()
        unique_count = int(non_null.nunique()) if len(non_null) else 0
        samples: list[str] = []
        for value in non_null.drop_duplicates().head(MAX_SAMPLE_VALUES):
            text = _text(value)
            if text is not None:
                samples.append(text)
        categorical_allowed = semantic_type in {"categorical", "boolean", "datetime"} or (
            semantic_type == "numerical" and 0 < unique_count <= MAX_NUMERIC_CATEGORIES
        )
        profiles.append(
            {
                "name": name,
                "dtype": str(series.dtype),
                "semantic_type": semantic_type,
                "unique_count": unique_count,
                "missing_count": int(series.isna().sum()),
                "sample_values": samples,
                "categorical_allowed": bool(categorical_allowed),
            }
        )
    return profiles


def _profile_map(profiles: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {profile["name"]: profile for profile in profiles}


def _require_column(
    profiles: dict[str, dict[str, Any]],
    column: str | None,
    *,
    role: str,
    field_label: str,
) -> dict[str, Any]:
    if not column:
        raise VisualizationConfigError(f"Select a {field_label}.")
    profile = profiles.get(column)
    if profile is None:
        raise VisualizationConfigError(f'Column "{column}" does not exist in this dataset.')
    # An empty column has no values from which to infer a type. Allow it so an
    # empty dataset produces an explicit empty chart instead of a type error.
    if profile["unique_count"] == 0:
        return profile
    semantic_type = profile["semantic_type"]
    if role == "numeric" and semantic_type != "numerical":
        raise VisualizationConfigError(f'"{column}" is not a numerical column and cannot be used as {field_label}.')
    if role == "category" and not profile["categorical_allowed"]:
        raise VisualizationConfigError(
            f'"{column}" has too many unique values to use as a category. Choose a categorical or low-cardinality column.'
        )
    if role == "numeric_or_datetime" and semantic_type not in {"numerical", "datetime"}:
        raise VisualizationConfigError(
            f'"{column}" must be a numerical or date/time column for the {field_label}.'
        )
    if role == "optional_category" and not profile["categorical_allowed"]:
        raise VisualizationConfigError(
            f'"{column}" has too many unique values to use for grouping.'
        )
    return profile


def _finite_numeric(series: pd.Series) -> pd.Series:
    numeric = pd.to_numeric(series, errors="coerce")
    return numeric.replace([np.inf, -np.inf], np.nan)


def _clean_numbers(series: pd.Series) -> pd.Series:
    return _finite_numeric(series).dropna()


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _sort_items(
    items: list[tuple[str, float]],
    sort: str,
) -> list[tuple[str, float]]:
    if sort == "category_asc":
        return sorted(items, key=lambda item: (item[0].casefold(), item[0]))
    if sort == "category_desc":
        return sorted(items, key=lambda item: (item[0].casefold(), item[0]), reverse=True)
    if sort == "value_asc":
        return sorted(items, key=lambda item: (item[1], item[0].casefold()))
    if sort == "value_desc":
        return sorted(items, key=lambda item: (-item[1], item[0].casefold()))
    return items


def _aggregate_categories(
    frame: pd.DataFrame,
    x_column: str,
    y_column: str | None,
    aggregation: str,
    sort: str,
    warnings: list[str],
) -> tuple[list[tuple[str, float]], int, int]:
    labels = frame[x_column].map(_category_text)
    missing_labels = int(frame[x_column].isna().sum())
    if missing_labels:
        warnings.append(
            f'{missing_labels} row(s) with no category value are shown as "(missing)".'
        )
    working = pd.DataFrame({"label": labels})
    missing_values = 0
    if y_column is None:
        if aggregation != "count":
            raise VisualizationConfigError(
                f"Select a numerical value column to use {AGGREGATION_LABELS[aggregation].lower()} aggregation."
            )
        working["value"] = 1.0
        grouped = working.groupby("label", sort=False, dropna=False)["value"].size()
    else:
        values = _finite_numeric(frame[y_column])
        missing_values = int(values.isna().sum())
        working["value"] = values
        if aggregation == "count":
            grouped = working.groupby("label", sort=False, dropna=False)["value"].count()
        elif aggregation == "sum":
            grouped = working.groupby("label", sort=False, dropna=False)["value"].sum(min_count=1)
        else:
            grouped = working.groupby("label", sort=False, dropna=False)["value"].agg(aggregation)

    items: list[tuple[str, float]] = []
    dropped_groups = 0
    for label, value in grouped.items():
        number = _as_float(value)
        if number is None:
            dropped_groups += 1
            continue
        items.append((str(label), number))
    if dropped_groups:
        warnings.append(
            f"{dropped_groups} category group(s) had no numerical values and were omitted."
        )

    omitted = 0
    if len(items) > MAX_CATEGORIES:
        ranked = sorted(items, key=lambda item: (abs(item[1]), item[0].casefold()), reverse=True)
        kept = ranked[:MAX_CATEGORIES]
        omitted = len(items) - MAX_CATEGORIES
        if aggregation in {"count", "sum"}:
            other_value = sum(value for _, value in ranked[MAX_CATEGORIES:])
            kept.append(("Other", other_value))
            warnings.append(
                f"{omitted} additional categories were combined into \"Other\" for readability."
            )
        else:
            warnings.append(
                f"Showing the {MAX_CATEGORIES} largest categories; {omitted} categories were omitted because "
                f"{AGGREGATION_LABELS[aggregation].lower()} cannot be meaningfully combined."
            )
        items = kept
    items = _sort_items(items, sort)
    return items, missing_values, omitted


def _aggregate_grouped_categories(
    frame: pd.DataFrame,
    x_column: str,
    y_column: str | None,
    group_column: str,
    aggregation: str,
    sort: str,
    warnings: list[str],
) -> tuple[list[str], list[dict[str, Any]], list[float], int, int]:
    working = pd.DataFrame({
        "label": frame[x_column].map(_category_text),
        "group": frame[group_column].map(_category_text),
    })
    missing_values = 0
    if y_column is None:
        if aggregation != "count":
            raise VisualizationConfigError("Select a numerical value column to use this aggregation.")
        working["value"] = 1.0
        grouped = working.groupby(["label", "group"], sort=False, dropna=False)["value"].size()
    else:
        values = _finite_numeric(frame[y_column])
        missing_values = int(values.isna().sum())
        working["value"] = values
        if aggregation == "count":
            grouped = working.groupby(["label", "group"], sort=False, dropna=False)["value"].count()
        elif aggregation == "sum":
            grouped = working.groupby(["label", "group"], sort=False, dropna=False)["value"].sum(min_count=1)
        else:
            grouped = working.groupby(["label", "group"], sort=False, dropna=False)["value"].agg(aggregation)

    group_counts = working.groupby("group", sort=False, dropna=False)["label"].count()
    group_names = list(group_counts.index)
    if len(group_names) > MAX_SCATTER_GROUPS:
        keep = set(group_counts.sort_values(ascending=False, kind="stable").head(MAX_SCATTER_GROUPS - 1).index)
        working.loc[~working["group"].isin(keep), "group"] = "Other"
        group_names = [str(name) for name in keep] + ["Other"]
        warnings.append(f"Showing {MAX_SCATTER_GROUPS - 1} groups; additional groups were combined into Other.")
        if y_column is None or aggregation in {"count", "sum"}:
            # Recompute after grouping rare values so their totals are combined accurately.
            if y_column is None:
                working["value"] = 1.0
                grouped = working.groupby(["label", "group"], sort=False, dropna=False)["value"].size()
            else:
                working["value"] = _finite_numeric(frame[y_column])
                if aggregation == "count":
                    grouped = working.groupby(["label", "group"], sort=False, dropna=False)["value"].count()
                else:
                    grouped = working.groupby(["label", "group"], sort=False, dropna=False)["value"].sum(min_count=1)
        else:
            warnings.append("Rare groups are combined as Other before calculating the selected aggregation.")
            working["value"] = _finite_numeric(frame[y_column])
            grouped = working.groupby(["label", "group"], sort=False, dropna=False)["value"].agg(aggregation)

    pairs: dict[tuple[str, str], float] = {}
    for (label, group), value in grouped.items():
        number = _as_float(value)
        if number is not None:
            pairs[(str(label), str(group))] = number
    category_totals: dict[str, float] = {}
    for (label, _group), value in pairs.items():
        category_totals[label] = category_totals.get(label, 0.0) + value
    category_items = [(label, value) for label, value in category_totals.items()]
    if len(category_items) > MAX_CATEGORIES:
        category_items = sorted(category_items, key=lambda item: abs(item[1]), reverse=True)[:MAX_CATEGORIES]
        warnings.append(f"Showing the {MAX_CATEGORIES} largest categories; additional categories were omitted.")
    ordered = _sort_items(category_items, sort)
    labels = [label for label, _ in ordered]
    groups = sorted({group for _label, group in pairs})
    series = [{"name": group, "values": [float(pairs.get((label, group), 0.0)) for label in labels]} for group in groups]
    totals = [sum(item["values"][index] for item in series) for index in range(len(labels))]
    return labels, series, totals, missing_values, len(labels)


def _title(chart_type: str, **parts: str | None) -> str:
    if chart_type == "bar":
        value = parts.get("y")
        label = AGGREGATION_LABELS[parts["aggregation"] or "count"]
        return f"{label} of {value} by {parts['x']}" if value else f"Row count by {parts['x']}"
    if chart_type == "pie":
        value = parts.get("y")
        label = AGGREGATION_LABELS[parts["aggregation"] or "count"]
        return f"{label} of {value} by {parts['x']}" if value else f"Category share of {parts['x']}"
    if chart_type == "histogram":
        return f"Distribution of {parts['x']}"
    if chart_type == "scatter":
        return f"{parts['y']} vs {parts['x']}"
    if chart_type == "line":
        return f"{parts['y']} over {parts['x']}"
    if chart_type == "box":
        return f"Distribution of {parts['x']}" + (f" by {parts['group']}" if parts.get("group") else "")
    if chart_type == "heatmap":
        method = (parts.get("method") or "pearson").capitalize()
        return f"{method} correlation heatmap"
    return "Visualization"


def _histogram(frame: pd.DataFrame, x_column: str, bins: int, warnings: list[str]) -> dict[str, Any]:
    values = _clean_numbers(frame[x_column])
    missing = int(len(frame) - len(values))
    if missing:
        warnings.append(f"{missing} missing or non-numerical value(s) were excluded from the histogram.")
    if not len(values):
        warnings.append("No numerical values are available for a histogram.")
        return {"bins": [], "x_label": x_column, "bin_count": bins, "min": None, "max": None}

    minimum = float(values.min())
    maximum = float(values.max())
    if minimum == maximum:
        padding = abs(minimum) * 0.01 or 0.5
        minimum -= padding
        maximum += padding
        warnings.append("The selected column is constant; the histogram range was expanded to show one bin.")

    counts, edges = np.histogram(values.to_numpy(), bins=bins, range=(minimum, maximum))
    bin_rows = []
    for index, count in enumerate(counts):
        start = float(edges[index])
        end = float(edges[index + 1])
        bin_rows.append({"start": start, "end": end, "count": int(count), "label": f"{start:.4g} – {end:.4g}"})
    return {
        "bins": bin_rows,
        "x_label": x_column,
        "bin_count": bins,
        "min": float(values.min()),
        "max": float(values.max()),
    }


def _scatter(
    frame: pd.DataFrame,
    x_column: str,
    y_column: str,
    group_column: str | None,
    opacity: float,
    point_size: int,
    color_column: str | None,
    warnings: list[str],
) -> tuple[dict[str, Any], int]:
    x_values = _finite_numeric(frame[x_column])
    y_values = _finite_numeric(frame[y_column])
    working = pd.DataFrame({"x": x_values, "y": y_values})
    if group_column:
        working["group"] = frame[group_column].map(_category_text)
    if color_column:
        working["color_value"] = _finite_numeric(frame[color_column])
    valid = working.dropna(subset=["x", "y"])
    missing = int(len(frame) - len(valid))
    if missing:
        warnings.append(f"{missing} row(s) with missing or non-numerical X/Y values were excluded from the scatter plot.")

    total = len(valid)
    truncated = total > MAX_SCATTER_POINTS
    if truncated:
        step = math.ceil(total / MAX_SCATTER_POINTS)
        valid = valid.iloc[::step]
        warnings.append(
            f"Showing a deterministic sample of {len(valid):,} of {total:,} valid points for performance."
        )

    if group_column and len(valid):
        group_counts = valid["group"].value_counts()
        if len(group_counts) > MAX_SCATTER_GROUPS:
            keep_count = MAX_SCATTER_GROUPS - 1
            kept = set(
                group_counts.sort_values(ascending=False, kind="stable").head(keep_count).index
            )
            combined = len(group_counts) - len(kept)
            valid = valid.copy()
            valid.loc[~valid["group"].isin(kept), "group"] = "Other"
            warnings.append(
                f"Showing the {keep_count} most frequent groups; {combined} additional group(s) "
                f'were combined into "Other".'
            )

    points = []
    for _, row in valid.iterrows():
        point: dict[str, Any] = {"x": float(row["x"]), "y": float(row["y"])}
        if group_column:
            point["group"] = str(row["group"])
        if color_column and _as_float(row.get("color_value")) is not None:
            point["color_value"] = _as_float(row["color_value"])
        points.append(point)
    groups = sorted({point["group"] for point in points if "group" in point}) if group_column else []
    return {
        "points": points,
        "x_label": x_column,
        "y_label": y_column,
        "group_label": group_column,
        "color_label": color_column,
        "groups": groups,
        "opacity": opacity,
        "point_size": point_size,
    }, total


def _line(
    frame: pd.DataFrame,
    x_column: str,
    y_column: str,
    x_type: str,
    aggregation: str,
    sort: str,
    group_column: str | None,
    warnings: list[str],
) -> tuple[dict[str, Any], int, int]:
    y_values = _finite_numeric(frame[y_column])
    if x_type == "datetime":
        x_values = pd.to_datetime(frame[x_column], errors="coerce", format="mixed")
        invalid_x = int((frame[x_column].notna() & x_values.isna()).sum())
        if invalid_x:
            warnings.append(f"{invalid_x} value(s) could not be parsed as dates and were excluded.")
    else:
        x_values = _finite_numeric(frame[x_column])

    working = pd.DataFrame({"x": x_values, "y": y_values, "order": range(len(frame))})
    if group_column:
        working["group"] = frame[group_column].map(_category_text)
    valid = working.dropna(subset=["x", "y"])
    missing = int(len(frame) - len(valid))
    if missing:
        warnings.append(f"{missing} row(s) with missing or invalid X/Y values were excluded from the line chart.")

    if not len(valid):
        warnings.append("No valid X/Y pairs are available for a line chart.")
        return {
            "points": [],
            "x_label": x_column,
            "y_label": y_column,
            "x_type": x_type,
            "aggregation": aggregation,
            "sort": sort,
        }, 0, 0

    if group_column:
        group_counts = valid["group"].value_counts()
        if len(group_counts) > MAX_SCATTER_GROUPS:
            kept = set(group_counts.head(MAX_SCATTER_GROUPS - 1).index)
            valid = valid.copy()
            valid.loc[~valid["group"].isin(kept), "group"] = "Other"
            warnings.append(
                f"Showing the {MAX_SCATTER_GROUPS - 1} most frequent line series; remaining groups are combined into Other."
            )

    group_keys = ["group", "x"] if group_column else "x"
    if aggregation == "count":
        grouped = valid.groupby(group_keys, sort=False)["y"].count()
    elif aggregation == "sum":
        grouped = valid.groupby(group_keys, sort=False)["y"].sum(min_count=1)
    else:
        grouped = valid.groupby(group_keys, sort=False)["y"].agg(aggregation)

    points: list[dict[str, Any]] = []
    for grouped_key, y_value in grouped.items():
        y_number = _as_float(y_value)
        if y_number is None:
            continue
        if group_column:
            group_value, x_value = grouped_key
        else:
            x_value = grouped_key
        if x_type == "datetime":
            x_value = pd.Timestamp(x_value).isoformat()
        else:
            x_value = float(x_value)
        point = {"x": x_value, "y": y_number}
        if group_column:
            point["group"] = str(group_value)
        points.append(point)

    if sort == "x_desc":
        points.sort(key=lambda point: (point.get("group", ""), point["x"]), reverse=True)
    elif sort == "x_asc":
        points.sort(key=lambda point: (point.get("group", ""), point["x"]))
    # With sort == "none", groupby(sort=False) already preserves first-seen order.

    total = len(points)
    if total > MAX_LINE_POINTS:
        points = points[:MAX_LINE_POINTS]
        warnings.append(f"Showing the first {MAX_LINE_POINTS:,} of {total:,} aggregated line points.")
    return {
        "points": points,
        "x_label": x_column,
        "y_label": y_column,
        "x_type": x_type,
        "aggregation": aggregation,
        "sort": sort,
        "group_label": group_column,
        "groups": sorted({point["group"] for point in points if "group" in point}),
    }, int(len(valid)), total


def _box(
    frame: pd.DataFrame,
    x_column: str,
    group_column: str | None,
    warnings: list[str],
) -> tuple[dict[str, Any], int]:
    values = _finite_numeric(frame[x_column])
    missing = int(values.isna().sum())
    if missing:
        warnings.append(f"{missing} missing or non-numerical value(s) were excluded from the box plot.")

    labels = frame[group_column].map(_category_text) if group_column else pd.Series(["All values"] * len(frame), index=frame.index)
    working = pd.DataFrame({"group": labels, "value": values}).dropna(subset=["value"])
    total = len(working)
    if not total:
        warnings.append("No numerical values are available for a box plot.")
        return {"groups": [], "feature": x_column, "group_label": group_column}, 0

    group_names = list(working.groupby("group", sort=False, dropna=False).groups.keys())
    omitted_groups = 0
    if len(group_names) > MAX_BOX_GROUPS:
        counts = working.groupby("group", sort=False, dropna=False)["value"].count()
        group_names = list(counts.sort_values(ascending=False).head(MAX_BOX_GROUPS).index)
        omitted_groups = len(counts) - len(group_names)
        warnings.append(
            f"Showing the {MAX_BOX_GROUPS} largest groups; {omitted_groups} group(s) were omitted."
        )

    groups = []
    for name in group_names:
        group_values = working.loc[working["group"] == name, "value"].to_numpy(dtype=float)
        if not len(group_values):
            continue
        q1, median, q3 = np.percentile(group_values, [25, 50, 75])
        iqr = q3 - q1
        lower_bound = q1 - 1.5 * iqr
        upper_bound = q3 + 1.5 * iqr
        inliers = group_values[(group_values >= lower_bound) & (group_values <= upper_bound)]
        outliers = group_values[(group_values < lower_bound) | (group_values > upper_bound)]
        outlier_values = sorted(float(value) for value in outliers[:MAX_OUTLIERS_PER_GROUP])
        groups.append(
            {
                "label": str(name),
                "count": int(len(group_values)),
                "q1": float(q1),
                "median": float(median),
                "q3": float(q3),
                "lower_whisker": float(inliers.min()) if len(inliers) else float(q1),
                "upper_whisker": float(inliers.max()) if len(inliers) else float(q3),
                "outliers": outlier_values,
                "outlier_count": int(len(outliers)),
            }
        )
    return {"groups": groups, "feature": x_column, "group_label": group_column}, total


def _heatmap(
    frame: pd.DataFrame,
    columns: list[str],
    method: str,
    profiles: dict[str, dict[str, Any]],
    warnings: list[str],
) -> dict[str, Any]:
    selected = list(dict.fromkeys(columns))
    if len(selected) < 2:
        raise VisualizationConfigError("Select at least two numerical columns for a heatmap.")
    if len(selected) > MAX_HEATMAP_COLUMNS:
        raise VisualizationConfigError(f"Select no more than {MAX_HEATMAP_COLUMNS} numerical columns for a heatmap.")
    for column in selected:
        _require_column(profiles, column, role="numeric", field_label="heatmap column")

    numeric = frame[selected].apply(_finite_numeric)
    empty_columns = [column for column in selected if numeric[column].dropna().empty]
    if empty_columns:
        warnings.append(
            "Column(s) with no valid numerical values have undefined correlations: "
            + ", ".join(empty_columns)
            + "."
        )
    constant_columns = [
        column
        for column in selected
        if column not in empty_columns and numeric[column].dropna().nunique() <= 1
    ]
    if constant_columns:
        warnings.append(
            "Constant column(s) have an undefined correlation: " + ", ".join(constant_columns) + "."
        )
    missing_cells = int(numeric.isna().sum().sum())
    if missing_cells:
        warnings.append(
            "Correlations use pairwise complete observations; missing values were excluded per column pair."
        )

    correlation = numeric.corr(method=method)
    matrix: list[list[float | None]] = []
    counts: list[list[int]] = []
    for left in selected:
        row_values: list[float | None] = []
        count_values: list[int] = []
        for right in selected:
            value = _as_float(correlation.loc[left, right])
            row_values.append(value)
            count_values.append(int(numeric[[left, right]].dropna().shape[0]))
        matrix.append(row_values)
        counts.append(count_values)

    finite = [value for row in matrix for value in row if value is not None]
    return {
        "columns": selected,
        "matrix": matrix,
        "counts": counts,
        "method": method,
        "min": min(finite) if finite else None,
        "max": max(finite) if finite else None,
    }


def build_visualization(frame: pd.DataFrame, request: dict[str, Any]) -> dict[str, Any]:
    """Validate a chart request and return JSON-safe chart data."""
    chart_type = request.get("chart_type")
    if chart_type not in SUPPORTED_CHARTS:
        raise VisualizationConfigError("Unsupported chart type.")
    aggregation = request.get("aggregation") or "count"
    if aggregation not in AGGREGATIONS:
        raise VisualizationConfigError("Unsupported aggregation method.")
    sort = request.get("sort") or "none"
    bins = int(request.get("bins") or 10)
    if not 2 <= bins <= 100:
        raise VisualizationConfigError("Histogram bins must be between 2 and 100.")
    opacity = float(request.get("opacity") or 0.75)
    if not 0.1 <= opacity <= 1:
        raise VisualizationConfigError("Point opacity must be between 0.1 and 1.")
    point_size = int(request.get("point_size") or 5)
    if not 2 <= point_size <= 15:
        raise VisualizationConfigError("Point size must be between 2 and 15.")

    prepared = prepare_frame(frame)
    profiles = _profile_map(profile_columns(prepared))
    warnings: list[str] = []
    summary: dict[str, Any] = {"rows_total": int(len(prepared))}
    title = "Visualization"
    data: dict[str, Any]
    rows_used = 0
    missing_values = 0
    truncated = False

    if chart_type in {"bar", "pie"}:
        x_column = request.get("x_column")
        y_column = request.get("y_column") or None
        group_column = (request.get("group_column") or None) if chart_type == "bar" else None
        _require_column(profiles, x_column, role="category", field_label="category")
        if y_column:
            _require_column(profiles, y_column, role="numeric", field_label="value column")
        if group_column:
            _require_column(profiles, group_column, role="optional_category", field_label="grouping column")
            if str(group_column) == str(x_column) or str(group_column) == str(y_column):
                raise VisualizationConfigError("The grouping column must be different from the category and value columns.")
        allowed_sorts = {"none", "category_asc", "category_desc", "value_asc", "value_desc"}
        if sort not in allowed_sorts:
            raise VisualizationConfigError("Unsupported sorting option for this chart.")
        if group_column:
            labels, series, values, missing_values, _category_count = _aggregate_grouped_categories(
                prepared, str(x_column), y_column, str(group_column), aggregation, sort, warnings
            )
            rows_used = int(len(prepared))
            data = {
                "labels": labels,
                "values": values,
                "series": series,
                "x_label": str(x_column),
                "y_label": y_column,
                "group_label": str(group_column),
                "aggregation": aggregation,
                "sort": sort,
                "omitted_categories": max(0, int(profiles[str(x_column)]["unique_count"]) - len(labels)),
            }
            omitted = int(data["omitted_categories"])
        else:
            items, missing_values, omitted = _aggregate_categories(
                prepared, str(x_column), y_column, aggregation, sort, warnings
            )
            values = [value for _, value in items]
        if chart_type == "pie":
            if any(value < 0 for value in values):
                raise VisualizationConfigError("Pie chart values must be non-negative.")
            total = sum(values)
            if total <= 0:
                raise VisualizationConfigError("Pie chart values must total more than zero.")
            percentages = [round(value / total * 100, 2) for value in values]
            data = {
                "labels": [label for label, _ in items],
                "values": [float(value) for value in values],
                "percentages": percentages,
                "x_label": str(x_column),
                "y_label": y_column,
                "aggregation": aggregation,
                "omitted_categories": omitted,
            }
            if omitted:
                warnings.append("Percentages are calculated from the displayed groups only.")
        else:
            if group_column:
                data["values"] = [float(value) for value in values]
            else:
                data = {
                    "labels": [label for label, _ in items],
                    "values": [float(value) for value in values],
                    "x_label": str(x_column),
                    "y_label": y_column,
                    "aggregation": aggregation,
                    "omitted_categories": omitted,
                }
        if not group_column:
            rows_used = int(len(prepared))
        title = _title(chart_type, x=str(x_column), y=y_column, aggregation=aggregation)

    elif chart_type == "histogram":
        x_column = request.get("x_column")
        _require_column(profiles, x_column, role="numeric", field_label="numerical feature")
        numeric_values = _finite_numeric(prepared[str(x_column)])
        data = _histogram(prepared, str(x_column), bins, warnings)
        missing_values = int(numeric_values.isna().sum())
        rows_used = int(numeric_values.notna().sum())
        title = _title(chart_type, x=str(x_column))

    elif chart_type == "scatter":
        x_column = request.get("x_column")
        y_column = request.get("y_column")
        group_column = request.get("group_column") or None
        color_column = request.get("color_column") or None
        _require_column(profiles, x_column, role="numeric", field_label="X-axis")
        _require_column(profiles, y_column, role="numeric", field_label="Y-axis")
        if str(x_column) == str(y_column):
            raise VisualizationConfigError("Scatter plot X and Y axes must be different columns.")
        if group_column:
            _require_column(profiles, group_column, role="optional_category", field_label="grouping column")
            if str(group_column) in {str(x_column), str(y_column)}:
                raise VisualizationConfigError("The grouping column must be different from the X and Y columns.")
        if color_column:
            _require_column(profiles, color_column, role="numeric", field_label="colour value")
            if str(color_column) in {str(x_column), str(y_column)}:
                raise VisualizationConfigError("The colour value column must be different from the X and Y columns.")
        data, total_valid = _scatter(
            prepared, str(x_column), str(y_column), group_column, opacity, point_size, color_column, warnings
        )
        missing_values = int(len(prepared) - total_valid)
        rows_used = int(len(data["points"]))
        truncated = total_valid > len(data["points"])
        title = _title(chart_type, x=str(x_column), y=str(y_column))

    elif chart_type == "line":
        x_column = request.get("x_column")
        y_column = request.get("y_column")
        group_column = request.get("group_column") or None
        x_profile = _require_column(profiles, x_column, role="numeric_or_datetime", field_label="X-axis")
        _require_column(profiles, y_column, role="numeric", field_label="Y-axis")
        if str(x_column) == str(y_column):
            raise VisualizationConfigError("Line chart X and Y axes must be different columns.")
        if group_column:
            _require_column(profiles, group_column, role="optional_category", field_label="grouping column")
            if str(group_column) in {str(x_column), str(y_column)}:
                raise VisualizationConfigError("The line grouping column must be different from X and Y columns.")
        if sort not in {"none", "x_asc", "x_desc"}:
            raise VisualizationConfigError("Unsupported sorting option for a line chart.")
        data, total_valid, total_points = _line(
            prepared,
            str(x_column),
            str(y_column),
            x_profile["semantic_type"],
            aggregation,
            sort,
            group_column,
            warnings,
        )
        missing_values = int(len(prepared) - total_valid)
        rows_used = total_valid
        truncated = total_points > len(data["points"])
        title = _title(chart_type, x=str(x_column), y=str(y_column))

    elif chart_type == "box":
        x_column = request.get("x_column")
        group_column = request.get("group_column") or None
        _require_column(profiles, x_column, role="numeric", field_label="numerical feature")
        if group_column:
            _require_column(profiles, group_column, role="optional_category", field_label="grouping column")
            if str(group_column) == str(x_column):
                raise VisualizationConfigError("The grouping column must be different from the numerical feature.")
        data, total_valid = _box(prepared, str(x_column), group_column, warnings)
        missing_values = int(_finite_numeric(prepared[str(x_column)]).isna().sum())
        rows_used = total_valid
        title = _title(chart_type, x=str(x_column), group=group_column)

    else:  # heatmap
        columns = request.get("columns") or []
        method = request.get("correlation") or "pearson"
        if method not in {"pearson", "spearman"}:
            raise VisualizationConfigError("Unsupported correlation method.")
        data = _heatmap(prepared, columns, method, profiles, warnings)
        missing_values = int(prepared[data["columns"]].apply(_finite_numeric).isna().sum().sum())
        rows_used = int(len(prepared))
        title = _title(chart_type, method=method)

    if missing_values and not any("missing" in warning.lower() for warning in warnings):
        warnings.append(f"{missing_values} missing value(s) were excluded as described by the chart calculation.")
    summary.update(
        {
            "rows_used": rows_used,
            "missing_values_skipped": missing_values,
            "truncated": bool(truncated),
            "warnings": warnings,
        }
    )
    return {
        "chart_type": chart_type,
        "title": title,
        "data": data,
        "summary": summary,
    }
