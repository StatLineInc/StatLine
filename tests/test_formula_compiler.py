"""Strict compiler equivalence, resource limits and reuse invariants."""

# pyright: reportPrivateUsage=false, reportPrivateImportUsage=false

from __future__ import annotations

import math
import random
import struct
from collections.abc import Callable, Iterator, Mapping
from decimal import Inexact, localcontext
from pathlib import Path
from typing import cast

import pytest
from statline.core.adapters.load import load_spec
from statline.core.formula import FormulaError, StatLineFormulaEngine
from statline.core.formula import engine as engine_module
from statline.core.formula._lowering import plain_snapshot
from statline.core.relate.native import score_native_pairwise


def _float_bits(value: object) -> bytes:
    assert type(value) is float
    return struct.pack(">d", value)


def _balanced_sum(size: int) -> str:
    if size == 1:
        return "1"
    half = size // 2
    return f"({_balanced_sum(half)} + {_balanced_sum(size - half)})"


def test_default_limit_is_256_and_other_limits_stay_in_force() -> None:
    engine = StatLineFormulaEngine()
    assert engine.max_nodes == 256
    assert engine.max_chars == 2048
    assert engine.max_depth == 24
    assert engine.max_abs_value == 1e100
    assert engine.max_exponent == 64.0
    assert engine.evaluate(_balanced_sum(64), {}) == 64.0
    with pytest.raises(FormulaError, match="128 AST nodes"):
        StatLineFormulaEngine(max_nodes=128).compile(_balanced_sum(64))
    with pytest.raises(FormulaError, match="256 AST nodes"):
        engine.compile(_balanced_sum(100))


def test_callable_cache_and_execution_do_not_reparse(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = StatLineFormulaEngine()
    fn = engine.compile("x / 8 + 2 * y")
    assert fn is engine.compile("x / 8 + 2 * y")
    plan = engine.compile_variables({"a": "x + 1", "b": "a * 2"})
    assert plan is engine.compile_variables({"a": "x + 1", "b": "a * 2"})

    def fail_parse(_expression: str) -> None:
        raise AssertionError("cached evaluation must not parse the AST")

    monkeypatch.setattr(engine, "_parse", fail_parse)
    assert fn({"x": 8, "y": 3}) == 7.0
    assert plan({"x": 4}) == {"a": 5.0, "b": 10.0}


@pytest.mark.parametrize(
    "expression, expected",
    [
        ("(1e16 + 1) - 1e16", 0.0),
        ("1e16 + (1 - 1e16)", 0.0),
        ("sum(1e16, 1, -1e16)", 1.0),
        ("-0.0 * 1", -0.0),
        ("-0.0 / 8", -0.0),
        ("0.0 / -8", -0.0),
        ("(-4) % 3", 2.0),
        ("(-4) // 3", -2.0),
        ("round(2.5)", 2.0),
        ("js_fixed(2.675, 2)", 2.67),
    ],
)
def test_constant_folding_keeps_exact_binary64(expression: str, expected: float) -> None:
    assert _float_bits(StatLineFormulaEngine().evaluate(expression, {})) == _float_bits(expected)


def test_randomized_scalar_differential() -> None:
    """Independent binary64 oracle with identical parenthesization and math calls."""
    randomizer = random.Random(0x5FE)
    engine = StatLineFormulaEngine()
    formulas: dict[str, Callable[[float, float, float], float]] = {
        "(x + y) * z / 8": lambda x, y, z: (x + y) * z / 8,
        "x + (y * z) - x": lambda x, y, z: x + (y * z) - x,
        "min(x, y, z) + max(x, y, z)": lambda x, y, z: min(x, y, z) + max(x, y, z),
        "sum(x, y, z, -x)": lambda x, y, z: math.fsum([x, y, z, -x]),
        "mean(x, y, z)": lambda x, y, z: math.fsum([x, y, z]) / 3,
        "sqrt(abs(x)) + log1p(abs(y))": lambda x, y, _z: math.sqrt(abs(x)) + math.log1p(abs(y)),
        "sin(x) * cos(y) + tan(z)": lambda x, y, z: math.sin(x) * math.cos(y) + math.tan(z),
        "pow(abs(x), 2) / 400": lambda x, _y, _z: abs(x) ** 2.0 / 400,
        "(x + y) * (x + y)": lambda x, y, _z: (x + y) * (x + y),
        "x if x > y else z": lambda x, y, z: x if x > y else z,
    }
    for expression, oracle in formulas.items():
        compiled = engine.compile(expression)
        for _ in range(200):
            x, y, z = (randomizer.uniform(-1000.0, 1000.0) for _ in range(3))
            assert _float_bits(compiled({"x": x, "y": y, "z": z})) == _float_bits(oracle(x, y, z))


@pytest.mark.parametrize(
    "expression, expected",
    [
        ("False and (1 / 0)", False),
        ("True or missing", True),
        ("1 if True else sqrt(-1)", 1),
        ("3 < 2 < missing", False),
        ("0 and (missing + 1)", 0),
    ],
)
def test_lazy_errors_are_not_hoisted(expression: str, expected: object) -> None:
    result = StatLineFormulaEngine().evaluate(expression, {})
    assert type(result) is type(expected)
    assert result == expected


@pytest.mark.parametrize(
    "expression, context, message",
    [
        ("'bad' + missing", {}, "Expected a number"),
        ("min('bad', missing)", {}, "Unknown variable"),
        ("(x * 2) * 0", {"x": 75.0}, "oversized"),
        ("x * 0", {"x": float("nan")}, "Non-finite"),
        ("x / 8", {"x": True}, "Expected a number"),
        ("pow(2, 65)", {}, "Exponent"),
        ("x + 1", {"x": "1"}, "Expected a number"),
        ("1 / 0", {}, "Division by zero"),
    ],
)
def test_guard_elimination_does_not_suppress_failures(
    expression: str, context: dict[str, object], message: str
) -> None:
    engine = StatLineFormulaEngine(max_abs_value=100.0)
    with pytest.raises(FormulaError, match=message):
        engine.evaluate(expression, context)


def test_js_fixed_is_not_folded_across_decimal_contexts() -> None:
    engine = StatLineFormulaEngine()
    with localcontext() as ctx:
        ctx.traps[Inexact] = False
        fn = engine.compile("js_fixed(2.675, 2)")
        assert fn({}) == 2.67
    with localcontext() as ctx:
        ctx.traps[Inexact] = True
        with pytest.raises(FormulaError, match="Math evaluation failed"):
            fn({})


def test_custom_mapping_keeps_lookup_and_truth_side_effects() -> None:
    reads: list[str] = []

    class Observed(Mapping[str, object]):
        def __getitem__(self, key: str) -> object:
            reads.append(key)
            if key == "x":
                return 2.0
            raise KeyError(key)

        def __iter__(self) -> Iterator[str]:
            yield "x"

        def __len__(self) -> int:
            reads.append("truth")
            return 1

    engine = StatLineFormulaEngine()
    observed = Observed()
    fn = engine.compile("(self.x + 1) * (self.x + 1)")
    assert fn({"self": observed}) == 9.0
    # Membership and retrieval are distinct operations for arbitrary Mapping.
    assert reads == ["x", "x", "x", "x"]
    reads.clear()
    assert engine.evaluate("1 if (True and self) else 0", {"self": observed}) == 1
    assert reads == ["truth", "truth"]


def test_pair_scope_classification_fusion_and_reuse(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[float] = []

    def counted_exp(value: float) -> float:
        calls.append(value)
        return math.exp(value)

    monkeypatch.setitem(engine_module._UNARY_MATH, "exp", counted_exp)
    engine = StatLineFormulaEngine()
    variables = {
        "constant": "2 + 3",
        "group": "exp(count)",
        "left": "exp(self.x)",
        "right": "exp(other.x)",
        "both": "exp(self.x + other.x)",
    }
    calculate = {"value": "constant + group + left + right + both + exp(self.x + other.x)"}
    program = engine.compile_pairwise(variables, calculate)
    assert dict(program.dependencies) == {
        "constant": "constant",
        "group": "group",
        "left": "self",
        "right": "other",
        "both": "pairwise",
        "value": "pairwise",
    }
    members: list[dict[str, object]] = [{"x": 1.0}, {"x": 2.0}, {"x": 3.0}]
    session = program.session(members)
    calls.clear()
    for left in range(3):
        for right in range(3):
            if left == right:
                continue
            x, y = cast(float, members[left]["x"]), cast(float, members[right]["x"])
            expected = (
                5 + math.exp(3) + math.exp(x) + math.exp(y) + math.exp(x + y) + math.exp(x + y)
            )
            assert session.evaluate(left, right)["value"] == expected
    # 1 group + 3 self + 3 other + 6 distinct ordered-pair computations.
    assert len(calls) == 13
    # A fresh event must never inherit the previous event's result cache.
    next_session = program.session([{"x": 4.0}, {"x": 5.0}])
    assert next_session.evaluate(0, 1)["value"] != session.evaluate(0, 1)["value"]


def test_symmetry_reuses_only_exact_mirrored_equality() -> None:
    engine = StatLineFormulaEngine()
    program = engine.compile_pairwise(
        {"same": "self.x == other.x", "difference": "self.x - other.x"}
    )
    assert program.symmetric
    session = program.session([{"x": 1}, {"x": 2}])
    assert session.evaluate(0, 1) == {"same": False, "difference": -1.0}
    assert len(session.mirrors) == 1
    assert session.evaluate(1, 0) == {"same": False, "difference": 1.0}
    assert not session.mirrors


def test_fused_shadowed_variables_do_not_reuse_stale_results() -> None:
    engine = StatLineFormulaEngine()
    program = engine.compile_pairwise(
        {"x": "self.x", "a": "x + 1"}, {"x": "other.x", "b": "x + 1", "out": "a + b"}
    )
    session = program.session([{"x": 1}, {"x": 5}])
    assert session.evaluate(0, 1) == {"x": 5, "b": 6.0, "out": 8.0}
    assert session.evaluate(1, 0) == {"x": 1, "b": 2.0, "out": 8.0}


def test_pairwise_invariant_is_lazy_not_eager() -> None:
    engine = StatLineFormulaEngine()
    program = engine.compile_pairwise({"safe": "0 if other.skip else self.x / self.den"})
    session = program.session([{"x": 1, "den": 0, "skip": False}, {"skip": True}, {"skip": False}])
    assert session.evaluate(0, 1) == {"safe": 0}
    with pytest.raises(FormulaError, match="variables.safe: Division by zero"):
        session.evaluate(0, 2)


def test_snapshot_eligibility_is_bounded() -> None:
    cyclic: dict[str, object] = {}
    cyclic["cycle"] = cyclic
    assert not plain_snapshot(cyclic)
    assert not plain_snapshot({str(i): i for i in range(5000)})
    assert plain_snapshot({"old": {"x": 1}, "new": {"x": 2}})


def test_native_reduction_keeps_left_to_right_accumulation() -> None:
    from dataclasses import replace

    root = Path(__file__).resolve().parents[1]
    native = load_spec(root / "examples/native_pairwise_v1/pairwise-elo.yaml").native_pairwise
    assert native is not None
    spec = replace(
        native,
        pair={"delta": "other.old.v"},
        result={"total": "pairwise.total"},
        expression="delta",
    )
    rows = [{"id": str(i)} for i in range(4)]
    previous = [{"id": str(i), "v": v} for i, v in enumerate([0.0, 1e16, 1.0, -1e16])]
    # Do not substitute sum/fsum/reassociation for the native JS += contract.
    result = score_native_pairwise(spec, rows, previous)
    assert result[0]["total"] == 0.0
