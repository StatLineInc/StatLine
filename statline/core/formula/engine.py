"""Canonical strict mathematical compiler. Only validated DSL nodes are lowered.

Generated code has an empty builtins namespace and references only compiler-owned
helpers, constants, and local context. No adapter source is executed as Python.
"""

from __future__ import annotations

import ast
import math
from collections.abc import Callable, Mapping
from decimal import ROUND_HALF_UP, Decimal, localcontext
from functools import cached_property, lru_cache
from typing import Any, ClassVar, Protocol, cast

from statline.core.formula._compiler import Compiler
from statline.core.formula._lowering import plain_snapshot
from statline.core.formula.dataset import DATASET_FUNCTIONS, dataset_aggregate
from statline.core.formula.errors import FormulaError
from statline.core.formula.plan import PairProgram
from statline.core.formula.types import FormulaCallable, FormulaValue, Memo

_MISSING = object()


class _CachedExpressionCompiler(Protocol):
    def __call__(self, expression: str) -> FormulaCallable: ...
    def cache_info(self) -> object: ...


class _CachedVariableCompiler(Protocol):
    def __call__(
        self, variables: tuple[tuple[str, str], ...]
    ) -> Callable[[Mapping[str, object]], dict[str, FormulaValue]]: ...
    def cache_info(self) -> object: ...


class StatLineFormulaEngine:
    """Compile and cache strict expressions and ordered variable plans."""

    _BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)
    _UNARY = (ast.UAdd, ast.USub, ast.Not)
    _CMPOPS = (ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE)
    _FUNCTIONS = frozenset(
        {
            "abs",
            "min",
            "max",
            "sum",
            "mean",
            "exp",
            "log",
            "log10",
            "log1p",
            "sqrt",
            "sin",
            "cos",
            "tan",
            "floor",
            "ceil",
            "pow",
            "round",
            "js_round",
            "js_fixed",
            "clamp",
        }
    )
    _DATASET_FUNCTIONS: ClassVar[dict[str, str]] = DATASET_FUNCTIONS

    def __init__(
        self,
        *,
        max_chars: int = 2048,
        max_nodes: int = 256,
        max_depth: int = 24,
        max_abs_value: float = 1e100,
        max_exponent: float = 64.0,
    ) -> None:
        if min(max_chars, max_nodes, max_depth) < 1 or max_abs_value <= 0 or max_exponent <= 0:
            raise ValueError("Formula limits must be positive")
        # Cached constant proofs depend on these limits. A new engine is needed
        # for a different policy; never mutate the policy behind live callables.
        self._max_chars = max_chars
        self._max_nodes = max_nodes
        self._max_depth = max_depth
        self._max_abs_value = max_abs_value
        self._max_exponent = max_exponent

    @property
    def max_chars(self) -> int:
        return self._max_chars

    @property
    def max_nodes(self) -> int:
        return self._max_nodes

    @property
    def max_depth(self) -> int:
        return self._max_depth

    @property
    def max_abs_value(self) -> float:
        return self._max_abs_value

    @property
    def max_exponent(self) -> float:
        return self._max_exponent

    @staticmethod
    @lru_cache(maxsize=512)
    def _parse(expression: str) -> ast.Expression:
        try:
            return ast.parse(expression, mode="eval")
        except (SyntaxError, ValueError, RecursionError) as exc:
            raise FormulaError(f"Invalid formula syntax: {exc}") from exc

    def _validated(self, expression: str) -> ast.expr:
        if not isinstance(cast(object, expression), str) or not expression.strip():
            raise FormulaError("Expression must be a non-empty string")
        if len(expression) > self.max_chars:
            raise FormulaError(f"Expression exceeds {self.max_chars} characters")
        parsed = self._parse(expression)
        if sum(1 for _ in ast.walk(parsed)) > self.max_nodes:
            raise FormulaError(f"Expression exceeds {self.max_nodes} AST nodes")
        self._validate(parsed, depth=0)
        return parsed.body

    @cached_property
    def compile(self) -> _CachedExpressionCompiler:
        return cast(_CachedExpressionCompiler, lru_cache(maxsize=2048)(self._compile_uncached))

    def _new_compiler(self, *, pairwise: bool = False) -> Compiler:
        return Compiler(
            max_abs_value=self.max_abs_value,
            operations={
                "_lookup": self._lookup,
                "_field": self._field,
                "_number": self._as_number,
                "_lookup_number": self._lookup_number,
                "_number_from_lookup": self._number_from_lookup,
                "_float": self._float_result,
                "_checked": self._checked,
                "_pow": self._pow,
                "_dataset": self._aggregate_value,
                "_divide": self._divide,
                "_floor_divide": self._floor_divide,
                "_modulo": self._modulo,
                "_node": self._node,
            },
            checked=self._checked,
            resolve_call=self._resolve_call,
            compare=self._compare,
            pairwise=pairwise,
        )

    def _compile_uncached(self, expression: str) -> FormulaCallable:
        node = self._validated(expression)
        compiler = self._new_compiler()
        compiler.count_repeats(node)
        lowered = compiler.lower(node)
        fn = compiler.callable(lowered, scalar=compiler.scalar(node))
        if not compiler.has_memo:
            return fn
        cacheable = compiler.cacheable

        def evaluate(context: Mapping[str, object]) -> FormulaValue:
            return fn(context, ({}, {}, {}, {}, {}) if cacheable(context) else None)

        return evaluate

    def evaluate(self, expression: str, context: Mapping[str, object]) -> FormulaValue:
        return self.compile(expression)(context)

    @cached_property
    def _compile_variable_plan(self) -> _CachedVariableCompiler:
        return cast(
            _CachedVariableCompiler, lru_cache(maxsize=512)(self._compile_variable_plan_uncached)
        )

    def compile_variables(
        self, variables: Mapping[str, str]
    ) -> Callable[[Mapping[str, object]], dict[str, FormulaValue]]:
        return self._compile_variable_plan(tuple(variables.items()))

    def _compile_variable_plan_uncached(
        self, variables: tuple[tuple[str, str], ...]
    ) -> Callable[[Mapping[str, object]], dict[str, FormulaValue]]:
        program = self._build_plan((variables,), pairwise=False)

        def evaluate(context: Mapping[str, object]) -> dict[str, FormulaValue]:
            caches: Memo | None = (
                ({}, {}, {}, {}, {}) if program.has_memo and plain_snapshot(context) else None
            )
            return program.run(context, caches)

        return evaluate

    def evaluate_variables(
        self, variables: Mapping[str, str], context: Mapping[str, object]
    ) -> dict[str, FormulaValue]:
        return self.compile_variables(variables)(context)

    @cached_property
    def _pair_program(self) -> Callable[[tuple[tuple[tuple[str, str], ...], ...]], PairProgram]:
        return lru_cache(maxsize=256)(self._compile_pair_program)

    def compile_pairwise(self, *sections: Mapping[str, str]) -> PairProgram:
        """Fuse ordered pair stages; caches are owned by a single group execution."""
        return self._pair_program(tuple(tuple(section.items()) for section in sections))

    def _compile_pair_program(
        self, sections: tuple[tuple[tuple[str, str], ...], ...]
    ) -> PairProgram:
        return self._build_plan(sections, pairwise=True)

    def _build_plan(
        self, sections: tuple[tuple[tuple[str, str], ...], ...], *, pairwise: bool
    ) -> PairProgram:
        compiler = self._new_compiler(pairwise=pairwise)
        parsed: list[list[tuple[str, ast.expr]]] = []
        for section in sections:
            entries: list[tuple[str, ast.expr]] = []
            for name, expression in section:
                if not name.isidentifier() or name.startswith("_") or name in self._FUNCTIONS:
                    raise FormulaError(f"Invalid variable name: {name!r}")
                try:
                    node = self._validated(expression)
                except FormulaError as exc:
                    raise FormulaError(f"variables.{name}: {exc}") from exc
                entries.append((name, node))
            parsed.append(entries)
        return compiler.plan(parsed)

    def _validate(self, node: ast.AST, depth: int) -> None:
        if depth > self.max_depth:
            raise FormulaError(f"Expression exceeds depth {self.max_depth}")
        if isinstance(node, ast.Expression):
            self._validate(node.body, depth + 1)
        elif isinstance(node, ast.Constant):
            if not (node.value is None or isinstance(node.value, (bool, int, float, str))):
                raise FormulaError("Unsupported constant type")
            if isinstance(node.value, str) and len(node.value) > 256:
                raise FormulaError("String constants cannot exceed 256 characters")
            self._checked(node.value)
        elif isinstance(node, ast.Name):
            if node.id.startswith("_"):
                raise FormulaError(f"Private name is forbidden: {node.id}")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("_"):
                raise FormulaError("Private field paths are forbidden")
            # Traversal is restricted to Mapping instances in _evaluate.
            self._validate(node.value, depth + 1)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, self._BINOPS):
            self._validate(node.left, depth + 1)
            self._validate(node.right, depth + 1)
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, self._UNARY):
            self._validate(node.operand, depth + 1)
        elif isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.And, ast.Or)):
            for item in node.values:
                self._validate(item, depth + 1)
        elif isinstance(node, ast.Compare) and all(isinstance(op, self._CMPOPS) for op in node.ops):
            self._validate(node.left, depth + 1)
            for item in node.comparators:
                self._validate(item, depth + 1)
        elif isinstance(node, ast.IfExp):
            self._validate(node.test, depth + 1)
            self._validate(node.body, depth + 1)
            self._validate(node.orelse, depth + 1)
        elif isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in (
                self._FUNCTIONS | self._DATASET_FUNCTIONS.keys()
            ):
                raise FormulaError("Function is not permitted")
            if node.keywords:
                raise FormulaError("Keyword arguments are not supported")
            if len(node.args) > 24:
                raise FormulaError("Too many function arguments")
            if node.func.id in self._DATASET_FUNCTIONS and (
                len(node.args) != 1
                or not isinstance(node.args[0], ast.Constant)
                or not isinstance(node.args[0].value, str)
                or not node.args[0].value.strip()
            ):
                raise FormulaError(f"{node.func.id} requires one literal header name")
            for item in node.args:
                self._validate(item, depth + 1)
        else:
            raise FormulaError(f"Unsupported syntax: {type(node).__name__}")

    def _checked(self, result: object) -> FormulaValue:
        if result is None or isinstance(result, (bool, str)):
            if isinstance(result, str) and len(result) > 4096:
                raise FormulaError("String result exceeds size limit")
            return result
        if isinstance(result, (int, float)):
            try:
                number = float(result)
            except (OverflowError, ValueError) as exc:
                raise FormulaError("Numeric result exceeds limits") from exc
            if not math.isfinite(number) or abs(number) > self._max_abs_value:
                raise FormulaError("Non-finite or oversized numeric result")
            return result
        raise FormulaError(f"Non-scalar formula value: {type(result).__name__}")

    def _number(self, value: object) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise FormulaError(f"Expected a number; got {type(value).__name__}")
        self._checked(value)  # Validate magnitude before conversion.
        return float(value)

    def _pow(self, base: float, exponent: float) -> float:
        if abs(exponent) > self._max_exponent:
            raise FormulaError("Exponent exceeds the configured limit")
        if base == 0 and exponent < 0:
            raise FormulaError("Cannot raise zero to a negative power")
        if base < 0 and not float(exponent).is_integer():
            raise FormulaError("Complex results are not permitted")
        result = base**exponent
        self._checked(result)  # Validate magnitude before numeric conversion.
        return float(result)

    def _node(self, value: object) -> object:
        # Fast path for the overwhelmingly common finite float. Mapping scopes
        # may be traversed but cannot be returned as a final formula value.
        if type(value) is float:
            return self._float_result(value)
        if isinstance(value, Mapping):
            return cast(Mapping[str, object], value)
        return self._checked(value)

    def _float_result(self, value: float) -> float:
        if not math.isfinite(value) or abs(value) > self._max_abs_value:
            raise FormulaError("Non-finite or oversized numeric result")
        return value

    def _as_number(self, value: object) -> float:
        # The operand has already been checked at its original evaluation point.
        if type(value) is float:
            return value
        if type(value) is int:
            return float(value)
        return self._number(value)

    def _lookup(self, context: Mapping[str, object], name: str) -> object:
        if type(context) is dict:
            value = cast(dict[str, object], context).get(name, _MISSING)
            if value is not _MISSING:
                return self._node(value)
        elif name in context:
            return self._node(context[name])
        raise FormulaError(f"Unknown variable '{name}'")

    def _lookup_number(self, context: Mapping[str, object], name: str) -> float:
        if type(context) is dict:
            value = cast(dict[str, object], context).get(name, _MISSING)
            if type(value) is float:
                return self._float_result(value)
            if value is not _MISSING:
                return self._as_number(self._node(value))
            raise FormulaError(f"Unknown variable '{name}'")
        return self._as_number(self._lookup(context, name))

    def _number_from_lookup(self, value: object, name: str, missing: object) -> float:
        if value is missing:
            raise FormulaError(f"Unknown variable '{name}'")
        return self._as_number(self._node(value))

    def _field(self, parent: object, name: str) -> object:
        if type(parent) is dict:
            value = cast(dict[str, object], parent).get(name, _MISSING)
            if value is not _MISSING:
                return self._node(value)
        elif isinstance(parent, Mapping):
            mapping = cast(Mapping[str, object], parent)
            if name in mapping:
                return self._node(mapping[name])
        raise FormulaError(f"Missing field '{name}'")

    def _divide(self, left: float, right: float) -> float:
        if right == 0:
            raise FormulaError("Division by zero")
        return self._float_result(left / right)

    def _floor_divide(self, left: float, right: float) -> float:
        if right == 0:
            raise FormulaError("Division by zero")
        return self._float_result(left // right)

    def _modulo(self, left: float, right: float) -> float:
        if right == 0:
            raise FormulaError("Division by zero")
        return self._float_result(left % right)

    def _compare(
        self, operation: Callable[[Any, Any], Any], ordered: bool, left: object, right: object
    ) -> bool:
        if ordered and not (isinstance(left, str) and isinstance(right, str)):
            left, right = self._as_number(left), self._as_number(right)
        return bool(operation(left, right))

    def _aggregate_value(self, context: Mapping[str, object], operation: str, header: str) -> float:
        # Dataset statistics were historically numeric-normalized at ingestion.
        return self._float_result(dataset_aggregate(context, operation, header))

    def _resolve_call(self, name: str, arity: int) -> Callable[..., FormulaValue]:
        """Resolve operation and arity once, never build a dispatch map at runtime.

        Python evaluates *all* arguments before this callable checks their numeric
        types, matching the former strict interpreter's exception precedence.
        """
        number = self._as_number
        check = self._checked
        if name == "abs" and arity == 1:

            def absolute(value: object) -> float:
                return abs(number(value))

            return absolute
        if name in _UNARY_MATH and arity == 1:
            function = _UNARY_MATH[name]

            def unary(value: object) -> FormulaValue:
                return check(function(number(value)))

            return unary
        if name == "pow" and arity == 2:

            def power(a: object, b: object) -> float:
                return self._pow(number(a), number(b))

            return power
        if name == "log" and arity == 1:

            def log(a: object) -> FormulaValue:
                return check(math.log(number(a)))

            return log
        if name == "log" and arity == 2:

            def log_base(a: object, b: object) -> FormulaValue:
                return check(math.log(number(a), number(b)))

            return log_base
        if name in ("min", "max") and arity == 2:
            extremum = min if name == "min" else max

            def two_extrema(a: object, b: object) -> float:
                return extremum(number(a), number(b))

            return two_extrema
        if name in ("round", "js_fixed") and arity in (1, 2):
            fixed = name == "js_fixed"

            def rounding(a: object, b: object = 0.0) -> float:
                return self._round(number(a), number(b), fixed=fixed)

            return rounding
        if name == "clamp" and arity == 3:

            def clamp(a: object, b: object, c: object) -> float:
                x, lo, hi = number(a), number(b), number(c)
                if lo > hi:
                    raise FormulaError("clamp(x, lo, hi) requires lo <= hi")
                return min(max(x, lo), hi)

            return clamp
        if name in ("min", "max", "sum", "mean") and arity:
            if name == "mean":

                def mean(*args: object) -> FormulaValue:
                    return check(math.fsum([number(arg) for arg in args]) / arity)

                return mean
            if name == "sum":

                def total(*args: object) -> FormulaValue:
                    return check(math.fsum([number(arg) for arg in args]))

                return total
            extremum = min if name == "min" else max

            def many_extrema(*args: object) -> float:
                return extremum([number(arg) for arg in args])

            return many_extrema
        if name in ("min", "max", "sum", "mean"):
            message = f"{name} requires at least one argument"
        elif name == "clamp":
            message = "clamp(x, lo, hi) requires lo <= hi"
        elif name == "pow":
            message = "pow(base, exponent) takes 2 arguments"
        elif name in ("round", "js_fixed", "log"):
            message = f"{name} takes 1 or 2 arguments"
        else:
            message = f"{name} requires exactly one number"

        def invalid(*args: object) -> FormulaValue:
            for arg in args:
                number(arg)
            raise FormulaError(message)

        return invalid

    def _round(self, value: float, ndigits: float, *, fixed: bool) -> float:
        if not ndigits.is_integer() or not -10 <= ndigits <= 10:
            raise FormulaError("Rounding precision must be an integer between -10 and 10")
        if not fixed:
            return self._float_result(float(round(value, int(ndigits))))
        if ndigits < 0:
            raise FormulaError("js_fixed decimals must be nonnegative")
        with localcontext() as ctx:
            ctx.prec = 150
            quantum = Decimal(1).scaleb(-int(ndigits))
            return self._float_result(
                float(Decimal.from_float(value).quantize(quantum, rounding=ROUND_HALF_UP))
            )


_UNARY_MATH: dict[str, Callable[[float], float]] = {
    "abs": abs,
    "exp": math.exp,
    "log10": math.log10,
    "log1p": math.log1p,
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "floor": math.floor,
    "ceil": math.ceil,
    "js_round": lambda x: math.floor(x + 0.5),
}

__all__ = ["FormulaCallable", "FormulaError", "FormulaValue", "StatLineFormulaEngine"]
