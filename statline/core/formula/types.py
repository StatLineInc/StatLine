"""Scalar formula and memoization types."""

from collections.abc import Callable, Mapping

FormulaValue = int | float | str | bool | None
FormulaCallable = Callable[[Mapping[str, object]], FormulaValue]

# Memo scopes: group/constant, self, other, current pair, mirrored pair.
Memo = tuple[
    dict[int, object], dict[int, object], dict[int, object], dict[int, object], dict[int, object]
]
GROUP, SELF, OTHER, UNKNOWN = 1, 2, 4, 8
