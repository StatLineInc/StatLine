"""Dataset aggregate context protocol shared by SFE and batch ingestion."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TypeAlias, cast

from statline.core.numeric import num as _num

DATASET_AGGREGATES_KEY = "__statline_dataset_aggregates__"
DATASET_FUNCTIONS = {
    "dataset_max": "max",
    "dataset_min": "min",
    "dataset_mean": "mean",
    "dataset_median": "median",
    "dataset_sum": "sum",
    "dataset_count": "count",
}
DATASET_OPERATIONS = frozenset(DATASET_FUNCTIONS.values())
DatasetRequirement: TypeAlias = tuple[str, str]


def dataset_aggregate(
    context: Mapping[str, object],
    operation: str,
    header: str,
) -> float:
    table_obj = context.get(DATASET_AGGREGATES_KEY)

    if not isinstance(table_obj, Mapping):
        return 0.0

    table = cast(Mapping[str, object], table_obj)

    values_obj = table.get(str(header).strip().casefold())

    if not isinstance(values_obj, Mapping):
        return 0.0

    values = cast(Mapping[str, object], values_obj)

    return _num(values.get(operation, 0.0))
