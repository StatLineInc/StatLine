"""StatLine JSON contract implemented exclusively by Pydantic Core."""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from json import JSONDecodeError
from typing import Any, cast

from pydantic_core import PydanticSerializationError, from_json, to_json

__all__ = ["JSONDecodeError", "dumps", "loads"]

_LOCATION = re.compile(r"at line (\d+) column (\d+)$")
_MIN_INT = -(2**63)
_MAX_INT = 2**64 - 1


def _decode_error(data: str | bytes | bytearray, error: ValueError) -> JSONDecodeError:
    # FastAPI recognizes this stdlib exception class; no stdlib JSON parsing is used.
    doc = data if isinstance(data, str) else bytes(data).decode("utf-8", errors="replace")
    match = _LOCATION.search(str(error))
    pos = 0
    if match is not None:
        line, column = map(int, match.groups())
        lines = doc.splitlines(keepends=True)
        pos = min(len(doc), sum(map(len, lines[: max(0, line - 1)])) + max(0, column - 1))
    return JSONDecodeError(str(error), doc, pos)


def _check_decoded(value: object) -> None:
    # Jiter can parse a finite-looking exponent into infinity even with allow_inf_nan=False.
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("JSON number exceeds the finite floating-point range")
    if isinstance(value, dict):
        for item in cast(dict[str, object], value).values():
            _check_decoded(item)
    elif isinstance(value, list):
        for item in cast(list[object], value):
            _check_decoded(item)


def loads(data: str | bytes | bytearray) -> Any:
    """Decode complete JSON; dynamic output is intentionally Any at this boundary."""
    try:
        value: Any = from_json(data, allow_inf_nan=False, allow_partial=False, cache_strings="keys")
        _check_decoded(value)
    except ValueError as error:
        raise _decode_error(data, error) from error
    return value


def _prepare(value: object, *, sort_keys: bool) -> object:
    # Unordered containers require explicit normalization.
    if isinstance(value, (set, frozenset)):
        raise PydanticSerializationError(
            "Sets must be explicitly converted to JSON-compatible arrays"
        )
    # Preserve the 64-bit integer serialization contract.
    if isinstance(value, int) and not isinstance(value, bool) and not _MIN_INT <= value <= _MAX_INT:
        raise PydanticSerializationError("Integer exceeds 64-bit range")
    if isinstance(value, dict):
        mapping = cast(dict[object, object], value)
        if any(not isinstance(key, str) for key in mapping):
            raise PydanticSerializationError("JSON object keys must be strings")
        strings = cast(dict[str, object], mapping)
        if sort_keys:
            return {key: _prepare(strings[key], sort_keys=True) for key in sorted(strings)}
        for item in strings.values():
            _prepare(item, sort_keys=False)
        return strings
    if isinstance(value, (list, tuple)):
        items = cast(tuple[object, ...] | list[object], value)
        if sort_keys:
            return [_prepare(item, sort_keys=True) for item in items]
        for item in items:
            _prepare(item, sort_keys=False)
        return items
    return value


def dumps(
    value: object,
    *,
    indent: int | None = None,
    sort_keys: bool = False,
    ensure_ascii: bool = False,
    fallback: Callable[[Any], Any] | None = None,
) -> bytes:
    """Encode JSON bytes with deterministic ordering when requested."""
    return to_json(
        _prepare(value, sort_keys=sort_keys),
        indent=indent,
        ensure_ascii=ensure_ascii,
        inf_nan_mode="null",
        fallback=fallback,
    )
