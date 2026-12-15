"""Compile adapter specifications into reusable execution plans."""

from __future__ import annotations

import ast
import math
import statistics
from collections.abc import Callable, Iterable, Mapping, Sequence
from types import MappingProxyType
from typing import SupportsFloat, SupportsIndex, TypeAlias, cast

from statline.core.adapters.hooks import get_registered as get_hooks
from statline.core.formula import FormulaError, get_formula_engine
from statline.core.formula._lowering import assign as _assign
from statline.core.formula._lowering import call as _call
from statline.core.formula._lowering import function as _function
from statline.core.formula._lowering import name as _name
from statline.core.formula._lowering import subscript as _subscript
from statline.core.formula.dataset import DATASET_AGGREGATES_KEY as _DATASET_AGGREGATES_KEY
from statline.core.formula.dataset import DATASET_FUNCTIONS as _DATASET_FUNCTIONS
from statline.core.formula.dataset import DATASET_OPERATIONS as _DATASET_OPERATIONS
from statline.core.formula.dataset import DatasetRequirement
from statline.core.numeric import finite as _finite
from statline.core.numeric import num as _num
from statline.core.numeric import safe_div as _safe_div
from statline.core.types.adapters import (
    AdapterSpec,
    CompiledAdapter,
    CompiledEfficiency,
    CompiledMetric,
    EffSpec,
    MappingProgram,
    MetricEvaluator,
    MetricSpec,
    SourceSpec,
    TransformSpec,
)

_ConvertibleToFloat: TypeAlias = SupportsFloat | SupportsIndex | str | bytes | bytearray
_TransformEvaluator: TypeAlias = Callable[[float, Mapping[str, object]], float]


def _numeric_or_none(value: object) -> float | None:
    """Return one finite numeric value without coercing arbitrary text to zero."""
    try:
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, str):
            stripped = value.strip().replace(",", ".")
            if not stripped:
                return None
            number = float(stripped)
        else:
            number = float(cast(_ConvertibleToFloat, value))
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def build_dataset_context(
    rows: Iterable[Mapping[str, object]],
    requirements: Sequence[DatasetRequirement] | None = None,
) -> Mapping[str, object]:
    """Precompute case-insensitive per-header aggregates for one submitted dataset.

    ``requirements=None`` preserves the public/full aggregate behavior. Compiled
    adapters pass their exact aggregate requirements so batch mapping only computes
    the headers and operations referenced by adapter expressions.
    """
    if requirements is not None:
        normalized = {
            (str(operation).strip().casefold(), str(header).strip().casefold())
            for operation, header in requirements
            if str(operation).strip().casefold() in _DATASET_OPERATIONS and str(header).strip()
        }
        if not normalized:
            empty_aggregates: dict[str, Mapping[str, float]] = {}
            return MappingProxyType({_DATASET_AGGREGATES_KEY: MappingProxyType(empty_aggregates)})

        operations_by_header: dict[str, set[str]] = {}
        for operation, header in normalized:
            operations_by_header.setdefault(header, set()).add(operation)

        required_numeric: dict[str, list[float]] = {
            header: []
            for header, operations in operations_by_header.items()
            if operations - {"count"}
        }
        required_counts: dict[str, int] = {
            header: 0
            for header, operations in operations_by_header.items()
            if "count" in operations
        }

        for row in rows:
            for raw_key, raw_value in row.items():
                key = str(raw_key).strip().casefold()
                operations = operations_by_header.get(key)
                if not operations:
                    continue
                if (
                    "count" in operations
                    and raw_value is not None
                    and (not isinstance(raw_value, str) or raw_value.strip())
                ):
                    required_counts[key] += 1
                if key in required_numeric:
                    number = _numeric_or_none(raw_value)
                    if number is not None:
                        required_numeric[key].append(number)

        required_aggregates: dict[str, Mapping[str, float]] = {}
        for header, operations in operations_by_header.items():
            values = required_numeric.get(header, [])
            aggregate: dict[str, float] = {}
            total: float | None = None
            for operation in operations:
                if operation == "count":
                    aggregate[operation] = float(required_counts.get(header, 0))
                elif operation == "max":
                    aggregate[operation] = max(values, default=0.0)
                elif operation == "min":
                    aggregate[operation] = min(values, default=0.0)
                elif operation in {"mean", "sum"}:
                    if total is None:
                        total = math.fsum(values) if values else 0.0
                    aggregate[operation] = (
                        total / len(values) if operation == "mean" and values else total
                    )
                elif operation == "median":
                    aggregate[operation] = statistics.median(values) if values else 0.0
            required_aggregates[header] = MappingProxyType(aggregate)

        return MappingProxyType({_DATASET_AGGREGATES_KEY: MappingProxyType(required_aggregates)})

    numeric: dict[str, list[float]] = {}
    counts: dict[str, int] = {}

    for row in rows:
        for raw_key, raw_value in row.items():
            key = str(raw_key).strip().casefold()
            if not key:
                continue
            if raw_value is not None and (not isinstance(raw_value, str) or raw_value.strip()):
                counts[key] = counts.get(key, 0) + 1
            number = _numeric_or_none(raw_value)
            if number is not None:
                numeric.setdefault(key, []).append(number)

    aggregates: dict[str, Mapping[str, float]] = {}
    for key in set(counts) | set(numeric):
        values = numeric.get(key, [])
        total = math.fsum(values) if values else 0.0
        aggregates[key] = MappingProxyType(
            {
                "max": max(values, default=0.0),
                "min": min(values, default=0.0),
                "mean": total / len(values) if values else 0.0,
                "median": statistics.median(values) if values else 0.0,
                "sum": total,
                "count": float(counts.get(key, 0)),
            }
        )

    return MappingProxyType({_DATASET_AGGREGATES_KEY: MappingProxyType(aggregates)})


def _sanitize_row(raw: Mapping[str, object]) -> dict[str, object]:
    """Create the trusted numeric context consumed by compiled evaluators."""
    return {str(key): _num(value) for key, value in raw.items()}


def _compile_numeric_expression(expr: str) -> Callable[[Mapping[str, object], float], float]:
    """Preserve the numeric adapter entrypoint using the canonical strict compiler."""
    try:
        evaluator = get_formula_engine().compile(expr)
    except FormulaError as error:
        raise FormulaError(f"Invalid adapter expression: {error}") from error
    # x is an explicit adapter input, not an implicit fallback for unknown names.
    uses_x = any(
        isinstance(node, ast.Name) and node.id == "x"
        for node in ast.walk(ast.parse(expr, mode="eval"))
    )

    def evaluate(context: Mapping[str, object], x: float) -> float:
        if uses_x:
            context = {**context, "x": x}
        result = evaluator(context)
        if type(result) is float:
            return result
        if isinstance(result, bool) or not isinstance(result, (int, float)):
            raise FormulaError(f"Expected a number; got {type(result).__name__}")
        return float(result)

    return evaluate


def _compile_source(source: SourceSpec) -> MetricEvaluator:
    if source.kind == "field":
        field = (source.field or "").strip()
        if not field:
            raise ValueError("Field source requires a non-empty field.")
        return lambda context: cast(float, context.get(field, 0.0))
    if source.kind == "const":
        if source.const is None:
            raise ValueError("Constant source requires const.")
        value = _num(source.const)
        return lambda _context: value
    if source.kind == "expr":
        expression = (source.expr or "").strip()
        if not expression:
            raise ValueError("Expression source requires a non-empty expr.")
        evaluator = _compile_numeric_expression(expression)
        return lambda context: evaluator(context, cast(float, context.get("x", 0.0)))
    raise ValueError(f"Unsupported source kind: {source.kind}")


def _compile_transform(spec: TransformSpec | None) -> _TransformEvaluator:
    if spec is None:
        return lambda value, _context: value

    params: dict[str, object] = dict(spec.params)
    if spec.kind == "expr":
        expression = str(params.get("expr", "")).strip()
        if not expression:
            raise ValueError("Expression transform requires a non-empty expr.")
        evaluator = _compile_numeric_expression(expression)
        return lambda value, context: evaluator(context, value)
    if spec.kind == "affine":
        scale = _num(params.get("scale", params.get("a", 1.0)))
        offset = _num(params.get("offset", params.get("b", 0.0)))
        return lambda value, _context: value * scale + offset
    if spec.kind == "scale":
        scale = _num(params["scale"])
        return lambda value, _context: value * scale
    if spec.kind == "clip":
        lower = _num(params["lo"])
        upper = _num(params["hi"])
        if lower > upper:
            raise ValueError("Clip transform requires lo <= hi.")
        return lambda value, _context: min(max(value, lower), upper)
    if spec.kind == "round":
        digits = int(_num(params["ndigits"]))
        return lambda value, _context: float(round(value, digits))
    if spec.kind != "custom":
        raise ValueError(f"Unknown transform kind '{spec.kind}'")

    name = str(params.get("name", "")).strip().casefold()
    if name == "linear":
        scale = _num(params.get("scale", 1.0))
        offset = _num(params.get("offset", 0.0))
        return lambda value, _context: value * scale + offset
    if name == "capped_linear":
        cap = _num(params["cap"])
        return lambda value, _context: min(value, cap)
    if name == "minmax":
        lower = _num(params["lo"])
        upper = _num(params["hi"])
        if lower > upper:
            raise ValueError("minmax transform requires lo <= hi.")
        return lambda value, _context: min(max(value, lower), upper)
    if name == "pct01":
        divisor = _num(params.get("by", 100.0)) or 100.0
        return lambda value, _context: value / divisor
    if name == "softcap":
        cap = _num(params["cap"])
        slope = _num(params.get("slope", 1.0))
        return lambda value, _context: value if value <= cap else cap + (value - cap) * slope
    if name == "log1p":
        scale = _num(params.get("scale", 1.0))
        return lambda value, _context: math.log1p(max(value, 0.0)) * scale
    raise ValueError(f"Unknown custom transform '{name}'")


def _compile_metric(metric: MetricSpec) -> CompiledMetric:
    if metric.source is None:
        raise ValueError(f"Metric '{metric.key}' is missing its source.")

    source = _compile_source(metric.source)

    if metric.transform is None:
        return CompiledMetric(
            metric.key,
            lambda context: _finite(source(context)),
        )

    transform = _compile_transform(metric.transform)

    def evaluate(context: Mapping[str, object]) -> float:
        return _finite(transform(source(context), context))

    return CompiledMetric(metric.key, evaluate)


def _compile_efficiency(efficiency: EffSpec) -> CompiledEfficiency:
    make = _compile_numeric_expression(efficiency.make)
    attempt = _compile_numeric_expression(efficiency.attempt)
    transform = _compile_transform(efficiency.transform)
    minimum = float(efficiency.min_den)
    if not math.isfinite(minimum) or minimum <= 0:
        raise ValueError(f"Efficiency '{efficiency.key}' requires min_den > 0.")

    threshold = max(1e-12, minimum)
    fallback_denominator = max(1.0, minimum)

    def evaluate(context: Mapping[str, object]) -> float:
        x = cast(float, context.get("x", 0.0))
        numerator = make(context, x)
        attempted = attempt(context, x)
        denominator = attempted if attempted >= threshold else fallback_denominator
        return _finite(transform(_safe_div(numerator, denominator), context))

    return CompiledEfficiency(efficiency.key, evaluate)


def _freeze_nested(table: Mapping[str, Mapping[str, float]]) -> Mapping[str, Mapping[str, float]]:
    return MappingProxyType(
        {name: MappingProxyType(dict(values)) for name, values in table.items()}
    )


def _dataset_requirements_from_expr(expr: str) -> set[DatasetRequirement]:
    """Return dataset aggregate operations referenced by one expression."""
    try:
        parsed = ast.parse(expr, mode="eval")
    except (SyntaxError, ValueError):
        return set()

    requirements: set[DatasetRequirement] = set()
    for node in ast.walk(parsed):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in _DATASET_FUNCTIONS
            and not node.keywords
            and len(node.args) == 1
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            header = node.args[0].value.strip().casefold()
            if header:
                requirements.add((_DATASET_FUNCTIONS[node.func.id], header))
    return requirements


def _dataset_requirements(
    metrics: Sequence[MetricSpec],
    efficiency: Sequence[EffSpec],
) -> tuple[DatasetRequirement, ...]:
    requirements: set[DatasetRequirement] = set()
    for metric in metrics:
        source = metric.source
        if source is not None and source.kind == "expr" and source.expr:
            requirements.update(_dataset_requirements_from_expr(source.expr))
        transform = metric.transform
        if transform is not None and transform.kind == "expr":
            requirements.update(
                _dataset_requirements_from_expr(str(transform.params.get("expr", "")))
            )
    for item in efficiency:
        requirements.update(_dataset_requirements_from_expr(item.make))
        requirements.update(_dataset_requirements_from_expr(item.attempt))
        transform = item.transform
        if transform is not None and transform.kind == "expr":
            requirements.update(
                _dataset_requirements_from_expr(str(transform.params.get("expr", "")))
            )
    return tuple(sorted(requirements))


def _mapping_number(result: object) -> float:
    """Apply the same numeric result contract as compile_expr."""
    if isinstance(result, bool) or not isinstance(result, (int, float)):
        raise FormulaError(f"Expected a number; got {type(result).__name__}")
    return float(result)


def _compile_mapping_program(
    metrics: Sequence[MetricSpec],
    efficiency: Sequence[EffSpec],
    metric_plan: tuple[CompiledMetric, ...],
    efficiency_plan: tuple[CompiledEfficiency, ...],
) -> MappingProgram:
    """Fuse ordered adapter stages using the canonical strict AST lowerer.

    The execution context is owned by the mapper. Expressions needing an x
    overlay retain the existing evaluator. Memo slots are local to each stage.
    """
    engine = get_formula_engine()
    compiler = engine._new_compiler()  # pyright: ignore[reportPrivateUsage]
    compiler._owns_context = True  # pyright: ignore[reportPrivateUsage]
    compiler.namespace.update(
        {
            "_finite": _finite,
            "_safe_div": _safe_div,
            "_mapping_number": _mapping_number,
        }
    )
    body: list[ast.stmt] = [_assign("_result", ast.Dict([], []))]

    def get_context(key: str) -> ast.expr:
        return ast.Call(
            ast.Attribute(_name("_ctx"), "get", ast.Load()),
            [ast.Constant(key), ast.Constant(0.0)],
            [],
        )

    def expression(expr: str, x: ast.expr, target: str) -> None:
        # Every formula is independently validated with the existing limits.
        node = engine._validated(expr)  # pyright: ignore[reportPrivateUsage]
        compiler.repeats.clear()
        compiler.slots.clear()
        compiler.uses_dataset = False
        compiler.count_repeats(node)
        compiler.dependencies(node)
        uses_x = any(isinstance(part, ast.Name) and part.id == "x" for part in ast.walk(node))
        if uses_x:
            helper = compiler.helper(("mapping_expr", expr), _compile_numeric_expression(expr))
            body.append(_assign(target, _call(helper, _name("_ctx"), x)))
            return

        # The fused path accepts only plain numeric contexts (and the opaque
        # aggregate table). Dataset-dependent expressions were never cached.
        compiler.local_memo = not compiler.uses_dataset
        lowered = compiler.lower(node, allow_memo=compiler.local_memo)
        body.extend(
            _assign(f"_local_memo{slot}", _name("_missing")) for slot in range(len(compiler.slots))
        )
        value = lowered if compiler.scalar(node) else _call("_checked", lowered)
        body.append(
            ast.Try(
                body=[_assign(target, value)],
                handlers=[
                    ast.ExceptHandler(
                        type=_name("_formula_error"),
                        name=None,
                        body=[ast.Raise(exc=None, cause=None)],
                    ),
                    ast.ExceptHandler(
                        type=_name("_errors"),
                        name="_error",
                        body=[ast.Expr(_call("_raise_math", _name("_error")))],
                    ),
                ],
                orelse=[],
                finalbody=[],
            )
        )
        # Keep numeric-result coercion outside the formula exception boundary.
        body.append(
            ast.If(
                test=ast.Compare(
                    _call("_type", _name(target)), [ast.IsNot()], [_name("_float_type")]
                ),
                body=[_assign(target, _call("_mapping_number", _name(target)))],
                orelse=[],
            )
        )

    def transform(spec: TransformSpec | None) -> None:
        if spec is None:
            return
        if spec.kind == "expr":
            expression(str(spec.params.get("expr", "")).strip(), _name("_value"), "_value")
        else:
            # Reuse the canonical transform implementation and parameter rules.
            helper = compiler.helper(("mapping_transform", len(body)), _compile_transform(spec))
            body.append(_assign("_value", _call(helper, _name("_value"), _name("_ctx"))))

    def store(key: str) -> None:
        body.extend(
            [
                _assign("_value", _call("_finite", _name("_value"))),
                ast.Assign([_subscript(_name("_result"), key, store=True)], _name("_value")),
                ast.Assign([_subscript(_name("_ctx"), key, store=True)], _name("_value")),
            ]
        )

    for metric in metrics:
        source = metric.source
        if source is None:
            raise ValueError(f"Metric '{metric.key}' is missing its source.")
        if source.kind == "field":
            body.append(_assign("_value", get_context((source.field or "").strip())))
        elif source.kind == "const":
            body.append(_assign("_value", ast.Constant(_num(source.const))))
        else:
            body.append(_assign("_x", get_context("x")))
            expression((source.expr or "").strip(), _name("_x"), "_value")
        transform(metric.transform)
        store(metric.key)

    for item in efficiency:
        minimum = float(item.min_den)
        threshold = max(1e-12, minimum)
        fallback = max(1.0, minimum)
        body.append(_assign("_x", get_context("x")))
        expression(item.make, _name("_x"), "_numerator")
        expression(item.attempt, _name("_x"), "_attempted")
        denominator = ast.IfExp(
            ast.Compare(_name("_attempted"), [ast.GtE()], [ast.Constant(threshold)]),
            _name("_attempted"),
            ast.Constant(fallback),
        )
        body.append(_assign("_value", _call("_safe_div", _name("_numerator"), denominator)))
        transform(item.transform)
        store(item.key)

    body.append(ast.Return(_name("_result")))
    args = ast.arguments(
        posonlyargs=[],
        args=[ast.arg(arg="_ctx")],
        kwonlyargs=[],
        kw_defaults=[],
        defaults=[],
    )
    module = ast.Module(body=[_function("_run_mapping", args, body)], type_ignores=[])
    # Only compiler-owned AST and validated formula nodes enter this module.
    exec(  # noqa: S102  # nosec B102 - validated compiler-owned AST
        compile(ast.fix_missing_locations(module), "<statline-mapping-plan>", "exec"),
        compiler.namespace,
    )
    run = cast(
        Callable[[dict[str, object]], dict[str, float]],
        compiler.namespace.pop("_run_mapping"),
    )
    return MappingProgram(metric_plan, efficiency_plan, run)


def _execute_mapping(
    adapter: CompiledAdapter,
    context: dict[str, object],
    dataset_context: Mapping[str, object] | None,
    *,
    fused: bool = False,
) -> dict[str, float]:
    """Execute the canonical metric and efficiency plans."""
    if dataset_context:
        context.update(dataset_context)

    program = adapter.mapping_program
    if (
        fused
        and program is not None
        and program.metrics is adapter.metric_plan
        and program.efficiency is adapter.efficiency_plan
        and all(
            type(key) is str and (key == _DATASET_AGGREGATES_KEY or type(value) is float)
            for key, value in context.items()
        )
    ):
        return program.run(context)

    output: dict[str, float] = {}

    for metric in adapter.metric_plan:
        value = metric.evaluate(context)
        output[metric.key] = value
        context[metric.key] = value

    for efficiency in adapter.efficiency_plan:
        value = efficiency.evaluate(context)
        output[efficiency.key] = value
        context[efficiency.key] = value

    return output


def try_map_plain_raw(
    adapter: CompiledAdapter,
    raw: Mapping[str, object],
    *,
    dataset_context: Mapping[str, object] | None = None,
) -> dict[str, float] | None:
    """Map native scalar inputs without intermediate normalization copies.

    Return None when the input requires the general mapping boundary.
    """
    if type(raw) is not dict or get_hooks(adapter.metadata.id) is not None:
        return None

    plain = cast(dict[object, object], raw)
    context: dict[str, object] = {}

    for key, value in plain.items():
        if type(key) is not str:
            return None

        if type(value) is float:
            context[key] = value if math.isfinite(value) else 0.0

        elif type(value) is int:
            try:
                context[key] = float(value)
            except OverflowError:
                context[key] = 0.0

        elif type(value) is str:
            stripped = value.strip().replace(",", ".")

            try:
                number = float(stripped) if stripped else 0.0
            except ValueError:
                number = 0.0

            context[key] = number if math.isfinite(number) else 0.0

        elif value is None or value is False:
            context[key] = 0.0

        elif value is True:
            context[key] = 1.0

        else:
            return None

    return _execute_mapping(adapter, context, dataset_context, fused=True)


def map_raw(
    adapter: CompiledAdapter,
    raw: Mapping[str, object],
    *,
    dataset_context: Mapping[str, object] | None = None,
) -> dict[str, float]:
    """Map one raw row through an adapter's precompiled execution plan."""
    hooks = get_hooks(adapter.metadata.id)

    raw_row = dict(raw)
    row: Mapping[str, object] = raw_row

    if hooks is not None:
        pre = getattr(hooks, "pre_map", None)

        if callable(pre):
            row = cast(
                Callable[[dict[str, object]], Mapping[str, object]],
                pre,
            )(raw_row)

    output = _execute_mapping(
        adapter,
        _sanitize_row(row),
        dataset_context,
    )

    if hooks is not None:
        post = getattr(hooks, "post_map", None)

        if callable(post):
            return cast(
                Callable[[dict[str, float]], dict[str, float]],
                post,
            )(output)

    return output


def compile_adapter(spec: AdapterSpec) -> CompiledAdapter:
    """Validate execution ownership and compile an immutable adapter plan."""
    if getattr(spec, "mapping", None):
        raise ValueError("Legacy mapping is unsupported; use typed source/transform.")

    keys = [metric.key for metric in spec.metrics] + [item.key for item in spec.efficiency]
    duplicate = next((key for key in keys if keys.count(key) > 1), None)
    if duplicate is not None:
        raise ValueError(f"Duplicate adapter output key '{duplicate}'.")

    # Validate the canonical formula language during adapter compilation.
    if spec.pairwise:
        strict_engine = get_formula_engine()
        for model_name, pairwise in spec.pairwise.items():
            for section, formulas in (
                ("variables", pairwise.variables),
                ("calculate", pairwise.calculate),
                ("output", pairwise.output),
            ):
                try:
                    strict_engine.compile_variables(formulas)
                except ValueError as exc:
                    raise ValueError(f"pairwise.{model_name}.{section}: {exc}") from exc

    metrics = tuple(spec.metrics)
    efficiency = tuple(spec.efficiency)
    metric_plan = tuple(_compile_metric(metric) for metric in metrics)
    efficiency_plan = tuple(_compile_efficiency(item) for item in efficiency)
    mapping_program = _compile_mapping_program(metrics, efficiency, metric_plan, efficiency_plan)
    return CompiledAdapter(
        metadata=spec.metadata,
        dimensions=MappingProxyType(dict(spec.dimensions)),
        sniff=spec.sniff,
        filters=MappingProxyType(dict(spec.filters)),
        score_profiles=MappingProxyType(dict(spec.score_profiles)),
        metrics=metrics,
        buckets=MappingProxyType(dict(spec.buckets)),
        weights=_freeze_nested(spec.weights),
        penalties=_freeze_nested(spec.penalties),
        efficiency=efficiency,
        metric_plan=metric_plan,
        efficiency_plan=efficiency_plan,
        mapping_program=mapping_program,
        dataset_requirements=_dataset_requirements(metrics, efficiency),
        pairwise=MappingProxyType(dict(spec.pairwise)),
        native_pairwise=spec.native_pairwise,
    )


compile_expr = _compile_numeric_expression
__all__ = ["build_dataset_context", "compile_adapter", "compile_expr", "map_raw"]
