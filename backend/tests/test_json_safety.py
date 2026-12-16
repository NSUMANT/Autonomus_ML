import json

import numpy as np
import pytest

from app.core.json_safety import normalize_json


def test_normalize_nested_numpy_non_finite_and_arrays():
    value = {
        "nested": [float("nan"), float("inf"), float("-inf"),
                   np.float64(np.nan), np.int64(7), (np.float32(1.5),)],
        "array": np.array([1.0, np.inf, 3.0]),
    }
    normalized = normalize_json(value)
    assert normalized == {
        "nested": [None, None, None, None, 7, [1.5]],
        "array": [1.0, None, 3.0],
    }
    json.dumps(normalized, allow_nan=False)


def test_xgboost_missing_nan_and_infinite_parameters_are_strict_json_safe():
    # XGBoost exposes `missing=np.nan` as an estimator parameter. Preserve it
    # during fit, but normalize the persisted/MLflow representation only.
    params = {"algorithm": "XGBoost", "estimator_parameters": {
        "missing": np.nan, "positive_infinity": float("inf"),
        "negative_infinity": np.float64("-inf"),
    }}
    normalized = normalize_json(params)
    assert normalized["estimator_parameters"] == {
        "missing": None, "positive_infinity": None, "negative_infinity": None,
    }
    json.dumps(normalized, allow_nan=False)


def test_normalize_preserves_standard_json_values():
    expected = {"string": "value", "number": 12, "float": 1.25, "bool": True, "null": None}
    assert normalize_json(expected) == expected


def test_normalize_rejects_unrecognized_objects():
    with pytest.raises(TypeError, match="not JSON-compatible"):
        normalize_json(object())
