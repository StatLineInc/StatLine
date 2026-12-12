# statline/slapi/schemas.py
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict

Row = Mapping[str, Any]
Rows = Sequence[Row]

Weights = dict[str, float]  # bucket -> weight
WeightsArg = str | Weights  # preset name OR bucket->weight override

Penalties = dict[str, float]  # bucket -> penalty (0..1)
Output = dict[str, Any]
Filters = dict[str, Any]

Caps = dict[str, float]
Context = dict[str, dict[str, float]]


class SniffIn(BaseModel):
    model_config: ClassVar[dict[str, Any]] = ConfigDict(extra="forbid")
    headers: Sequence[str]


class MapRowIn(BaseModel):
    model_config: ClassVar[dict[str, Any]] = ConfigDict(extra="forbid")
    adapter: str
    row: Row


class MapBatchIn(BaseModel):
    model_config: ClassVar[dict[str, Any]] = ConfigDict(extra="forbid")
    adapter: str
    rows: Rows


class ScoreRowIn(BaseModel):
    model_config: ClassVar[dict[str, Any]] = ConfigDict(extra="forbid")
    adapter: str
    row: Row

    # v2.1 preferred:
    weights: WeightsArg | None = None
    penalties_override: Penalties | None = None
    output: Output | None = None
    filters: Filters | None = None

    # v2.0 legacy (kept for compatibility):
    weights_override: Weights | str | None = None

    context: Context | None = None
    caps_override: Caps | None = None


class ScoreBatchIn(BaseModel):
    model_config: ClassVar[dict[str, Any]] = ConfigDict(extra="forbid")
    adapter: str
    rows: Rows

    weights: WeightsArg | None = None
    penalties_override: Penalties | None = None
    output: Output | None = None
    filters: Filters | None = None

    weights_override: Weights | str | None = None

    context: Context | None = None
    caps_override: Caps | None = None


class PriSingleIn(BaseModel):
    model_config: ClassVar[dict[str, Any]] = ConfigDict(extra="forbid")
    adapter: str
    row: Row  # NOTE: mapped metrics for /v2/calc/pri

    weights: WeightsArg | None = None
    penalties_override: Penalties | None = None
    output: Output | None = None

    weights_override: Weights | str | None = None
    context: Context | None = None
    caps_override: Caps | None = None


class PriBatchIn(BaseModel):
    model_config: ClassVar[dict[str, Any]] = ConfigDict(extra="forbid")
    adapter: str
    rows: Rows  # NOTE: mapped metrics for /v2/calc/pri/batch

    weights: WeightsArg | None = None
    penalties_override: Penalties | None = None
    output: Output | None = None

    weights_override: Weights | str | None = None
    context: Context | None = None
    caps_mode: str = "batch"  # "batch" | "clamps"
    caps_override: Caps | None = None
