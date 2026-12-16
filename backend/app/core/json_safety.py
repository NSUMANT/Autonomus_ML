"""Strict JSON normalization shared by API records and SQLAlchemy JSON fields."""
from __future__ import annotations

import json
import math
from collections.abc import Mapping
from typing import Any

import numpy as np
from sqlalchemy.types import JSON, TypeDecorator


def normalize_json(value: Any) -> Any:
    """Return a strict-JSON-safe copy without mutating training values."""
    if isinstance(value, np.ndarray):
        return normalize_json(value.tolist())
    if isinstance(value, np.generic):
        return normalize_json(value.item())
    if isinstance(value, Mapping):
        normalized = {str(key): normalize_json(item) for key, item in value.items()}
    elif isinstance(value, (list, tuple)):
        normalized = [normalize_json(item) for item in value]
    elif isinstance(value, float):
        normalized = value if math.isfinite(value) else None
    elif value is None or isinstance(value, (str, int, bool)):
        normalized = value
    else:
        # Do not silently stringify arbitrary objects: they usually indicate
        # that a response or persisted metadata schema has drifted.
        raise TypeError(f"{type(value).__name__} is not JSON-compatible")
    json.dumps(normalized, allow_nan=False)
    return normalized


class StrictJSON(TypeDecorator):
    """SQLAlchemy JSON that normalizes NumPy values and rejects invalid JSON."""

    impl = JSON
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> Any:
        return None if value is None else normalize_json(value)
