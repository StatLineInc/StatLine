"""Conventional scoring input normalization and efficiency denominator policy.

These are ingestion/scoring rules, not formula execution semantics.
"""

from __future__ import annotations

import math
from typing import SupportsFloat, SupportsIndex, TypeAlias, cast

_ConvertibleToFloat: TypeAlias = SupportsFloat | SupportsIndex | str | bytes | bytearray


def finite(x: float, default: float = 0.0) -> float:
    """Return a finite float or the supplied default."""
    try:
        value = float(x)
    except (TypeError, ValueError, OverflowError):
        return default

    return value if math.isfinite(value) else default


def num(value: object) -> float:
    """Normalize an input into a finite float, defaulting to zero."""

    # Already-normalized floating-point values.
    if type(value) is float:
        return value if math.isfinite(value) else 0.0

    # Successful native integer conversion always produces a finite float.
    if type(value) is int:
        try:
            return float(value)
        except OverflowError:
            return 0.0

    if value is None or value is False:
        return 0.0

    if value is True:
        return 1.0

    # Preserve existing conversion behavior for subclasses,
    # strings, and objects implementing numeric protocols.
    try:
        if isinstance(value, (int, float)):
            number = float(value)
        elif isinstance(value, str):
            stripped = value.strip().replace(",", ".")
            if not stripped:
                return 0.0
            number = float(stripped)
        else:
            number = float(cast(_ConvertibleToFloat, value))
    except (TypeError, ValueError, OverflowError):
        return 0.0

    return number if math.isfinite(number) else 0.0


def safe_div(left: float, right: float) -> float:
    """Divide using the conventional efficiency denominator safeguard."""
    return left / right if abs(right) > 1e-12 else 0.0
