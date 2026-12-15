"""Differential checks for the fused conventional mapping plan."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest
from statline import load_adapter, load_dataset
from statline.core.adapters.compile import compile_adapter
from statline.core.formula import FormulaError
from statline.core.scoring.map import safe_map_batch, safe_map_raw
from statline.core.types.adapters import (
    AdapterMetadata,
    AdapterSpec,
    CompiledMetric,
    EffSpec,
    MetricSpec,
    SourceSpec,
    TransformSpec,
)


def _adapter(*metrics: MetricSpec, efficiency: list[EffSpec] | None = None) -> AdapterSpec:
    return AdapterSpec(
        metadata=AdapterMetadata(title="Fusion", id="fusion.test", version="1", author="Test"),
        metrics=list(metrics),
        efficiency=efficiency or [],
    )


def test_fused_samples_match_dispatch_plan() -> None:
    for key, dataset in (
        ("sample.players", "SAMPLE/sample_players"),
        ("sample.teams", "SAMPLE/sample_teams"),
    ):
        adapter = load_adapter(key)
        rows = load_dataset(dataset)
        assert adapter.mapping_program is not None
        assert json.dumps(safe_map_batch(adapter, rows)) == json.dumps(
            safe_map_batch(replace(adapter, mapping_program=None), rows)
        )


def test_fused_dependencies_x_overlay_and_denominator() -> None:
    adapter = compile_adapter(
        _adapter(
            MetricSpec("a", SourceSpec("field", field="raw")),
            MetricSpec("b", SourceSpec("expr", expr="(a + 2) * (a + 2)")),
            MetricSpec(
                "c", SourceSpec("expr", expr="b + x"), TransformSpec("expr", {"expr": "x * 2"})
            ),
            MetricSpec("d", SourceSpec("expr", expr="0 if a == 0 else (1/a + 1/a)")),
            efficiency=[EffSpec("e", "c", "0", "test", min_den=2.0)],
        )
    )
    rows: list[dict[str, int | float]] = [
        {"raw": 0, "x": 3},
        {"raw": -0.0, "x": 2},
        {"raw": 2, "x": 1},
    ]
    assert json.dumps(safe_map_batch(adapter, rows)) == json.dumps(
        safe_map_batch(replace(adapter, mapping_program=None), rows)
    )


@pytest.mark.parametrize("expr", ["unknown + 1", "1 / a", "a * 1e100", "a > 0"])
def test_fused_errors_match_dispatch(expr: str) -> None:
    adapter = compile_adapter(_adapter(MetricSpec("a", SourceSpec("expr", expr=expr))))
    row = {"a": 0.0 if expr == "1 / a" else 2.0}
    with pytest.raises(FormulaError) as original:
        safe_map_raw(replace(adapter, mapping_program=None), row)
    with pytest.raises(FormulaError) as fused:
        safe_map_raw(adapter, row)
    assert str(fused.value) == str(original.value)


def test_changed_plan_does_not_use_stale_fusion() -> None:
    adapter = compile_adapter(_adapter(MetricSpec("a", SourceSpec("field", field="raw"))))
    changed = replace(adapter, metric_plan=(CompiledMetric("a", lambda _ctx: 123.0),))
    assert safe_map_raw(changed, {"raw": 1}) == {"a": 123.0}


def test_non_numeric_context_uses_dispatch() -> None:
    adapter = compile_adapter(_adapter(MetricSpec("a", SourceSpec("expr", expr="other.v + 1"))))
    assert safe_map_raw(adapter, {}, dataset_context={"other": {"v": 2}}) == {"a": 3.0}
