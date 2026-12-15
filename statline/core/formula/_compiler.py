"""Validated AST lowering, folding, dependency analysis and bytecode generation."""

from __future__ import annotations

import ast
import math
import operator
from collections import Counter
from collections.abc import Callable, Mapping
from functools import partial
from typing import Any, cast

from statline.core.formula._lowering import arguments as _arguments
from statline.core.formula._lowering import assign as _assign
from statline.core.formula._lowering import call as _call
from statline.core.formula._lowering import function as _function
from statline.core.formula._lowering import name as _name
from statline.core.formula._lowering import path as _path
from statline.core.formula._lowering import plain_snapshot
from statline.core.formula._lowering import raise_math as _raise_math
from statline.core.formula._lowering import raise_named as _raise_named
from statline.core.formula._lowering import store as _store
from statline.core.formula._lowering import subscript as _subscript
from statline.core.formula._lowering import truth_value as _truth_value
from statline.core.formula.dataset import DATASET_FUNCTIONS
from statline.core.formula.errors import FormulaError
from statline.core.formula.plan import PairProgram
from statline.core.formula.types import GROUP as _GROUP
from statline.core.formula.types import OTHER as _OTHER
from statline.core.formula.types import SELF as _SELF
from statline.core.formula.types import UNKNOWN as _UNKNOWN
from statline.core.formula.types import (
    FormulaValue,
    Memo,
)

_MATH_ERRORS = (ValueError, TypeError, ArithmeticError)
_MISSING = object()

_COMPARISONS: dict[type[ast.cmpop], Callable[[Any, Any], Any]] = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}


class Compiler:
    """Lower only validated AST; all generated identifiers are compiler-owned."""

    def __init__(
        self,
        *,
        max_abs_value: float,
        operations: dict[str, object],
        checked: Callable[[object], FormulaValue],
        resolve_call: Callable[[str, int], Callable[..., FormulaValue]],
        compare: Callable[[Callable[[Any, Any], Any], bool, object, object], bool],
        pairwise: bool = False,
    ) -> None:
        self.max_abs_value = max_abs_value
        self.checked = checked
        self.resolve_call = resolve_call
        self.compare = compare
        self.pairwise = pairwise
        self.namespace: dict[str, object] = {
            "__builtins__": {},
            **operations,
            "_dict": dict,
            "_errors": _MATH_ERRORS,
            "_raise_named": _raise_named,
            "_missing": _MISSING,
            "_store": _store,
            "_formula_error": FormulaError,
            "_raise_math": _raise_math,
            "_truth": bool,
            "_truth_value": _truth_value,
            "_type": type,
            "_float_type": float,
            "_abs": abs,
        }
        self.helpers: dict[object, str] = {}
        self.repeats: Counter[str] = Counter()
        self.bindings: dict[str, tuple[int, int]] = {}
        self.constants: dict[str, FormulaValue] = {}
        self.slots: dict[tuple[object, ...], int] = {}
        self.has_memo = False
        self.symmetric = False
        self.serial = 0
        self._keys: dict[ast.AST, str] = {}
        self.referenced: set[str] = set()
        self.uses_dataset = False
        self.has_memo = False
        self.symmetric = False
        self.serial = 0
        self.uses_dataset = False
        self._owns_context = False
        self.local_memo = False

    @staticmethod
    def scalar(node: ast.expr) -> bool:
        return isinstance(node, (ast.Constant, ast.BinOp, ast.UnaryOp, ast.Compare, ast.Call))

    def cacheable(self, context: Mapping[str, object]) -> bool:
        """Determine whether expression memoization is safe."""
        if self.uses_dataset or type(context) is not dict:
            return False

        plain_context = cast(dict[object, object], context)

        for key in plain_context:
            if type(key) is not str:
                return False

        for name in self.referenced:
            value = plain_context.get(name)

            if type(value) is not float and not plain_snapshot(value):
                return False

        return True

    def key(self, node: ast.expr) -> str:
        key = self._keys.get(node)
        if key is None:
            key = ast.dump(node)
            self._keys[node] = key
        return key

    def helper(self, key: object, fn: object) -> str:
        if key not in self.helpers:
            name = f"_h{len(self.helpers)}"
            self.helpers[key] = name
            self.namespace[name] = fn
        return self.helpers[key]

    def count_repeats(self, node: ast.expr) -> None:
        self.repeats.update(
            self.key(item)
            for item in ast.walk(node)
            if isinstance(item, (ast.BinOp, ast.UnaryOp, ast.Call, ast.Compare, ast.Attribute))
        )

    def dependencies(self, node: ast.expr) -> tuple[int, tuple[tuple[str, int], ...]]:
        # Function identifiers are syntax, not data dependencies.
        names: set[str] = set()
        mask = 0

        def visit(part: ast.AST) -> None:
            nonlocal mask
            if isinstance(part, ast.Call):
                if isinstance(part.func, ast.Name) and part.func.id in DATASET_FUNCTIONS:
                    mask |= _UNKNOWN
                for argument in part.args:
                    visit(argument)
                return
            if isinstance(part, ast.Name):
                names.add(part.id)
                return
            for child in ast.iter_child_nodes(part):
                visit(child)

        visit(node)
        self.referenced.update(names)
        self.uses_dataset |= bool(mask & _UNKNOWN)
        versions: list[tuple[str, int]] = []
        for name in sorted(names):
            if name in self.constants:
                versions.append((name, self.bindings[name][1]))
                continue
            default = (
                {"self": _SELF, "other": _OTHER, "count": _GROUP}.get(name, _UNKNOWN)
                if self.pairwise
                else _UNKNOWN
            )
            dep, version = self.bindings.get(name, (default, 0))
            mask |= dep
            versions.append((name, version))
        return mask, tuple(versions)

    def mirrored(self, node: ast.expr) -> bool:
        # Only direct mirrored scalar equality/inequality. No algebraic rewrites,
        # negation of deltas, or reciprocal Elo assumptions are permitted.
        if (
            not isinstance(node, ast.Compare)
            or len(node.ops) != 1
            or not isinstance(node.ops[0], (ast.Eq, ast.NotEq))
        ):
            return False
        left, right = _path(node.left), _path(node.comparators[0])
        return (
            left is not None
            and right is not None
            and len(left) > 1
            and left[1:] == right[1:]
            and {left[0], right[0]} == {"self", "other"}
            and "self" not in self.bindings
            and "other" not in self.bindings
        )

    def memo_scope(self, node: ast.expr, mask: int) -> int | None:
        if isinstance(node, (ast.Constant, ast.Name)):
            return None
        if self.pairwise:
            if mask in (0, _GROUP):
                return 0
            if mask in (_SELF, _SELF | _GROUP):
                return 1
            if mask in (_OTHER, _OTHER | _GROUP):
                return 2
            if self.mirrored(node):
                return 4
        if self.repeats.get(self.key(node), 0) > 1:
            return 3
        return None

    def memo(
        self, result: ast.expr, node: ast.expr, scope: int, versions: tuple[tuple[str, int], ...]
    ) -> ast.expr:
        key = (scope, self.key(node), versions)
        slot = self.slots.setdefault(key, len(self.slots))
        self.has_memo = True
        self.symmetric |= scope == 4
        if self.local_memo:
            # Mapping stages initialize these slots to the missing sentinel.
            # Lazy assignment preserves short-circuit and exception order.
            local = f"_local_memo{slot}"
            return ast.IfExp(
                ast.Compare(_name(local), [ast.IsNot()], [_name("_missing")]),
                _name(local),
                ast.NamedExpr(ast.Name(local, ast.Store()), result),
            )
        local = f"_memo{slot}"
        cache = _subscript(_name("_caches"), scope)
        get = ast.Call(
            ast.Attribute(cache, "get", ast.Load()), [ast.Constant(slot), _name("_missing")], []
        )
        found = ast.Compare(
            ast.NamedExpr(ast.Name(local, ast.Store()), get), [ast.IsNot()], [_name("_missing")]
        )
        test = ast.BoolOp(
            ast.And(), [ast.Compare(_name("_caches"), [ast.IsNot()], [ast.Constant(None)]), found]
        )
        return ast.IfExp(
            test,
            _name(local),
            _call("_store", _name("_caches"), ast.Constant(scope), ast.Constant(slot), result),
        )

    def expression(self, body: ast.expr) -> Callable[..., object]:
        tree = ast.Expression(ast.Lambda(_arguments(), body))
        code = compile(ast.fix_missing_locations(tree), "<statline-formula>", "eval")
        return cast(Callable[..., object], eval(code, self.namespace))

    def callable(self, node: ast.expr, *, scalar: bool) -> Callable[..., FormulaValue]:
        # Emit the strict error boundary into the actual callable, removing the
        # Python wrapper/dispatch on the common non-memoized execution path.
        value = node if scalar else _call("_checked", node)
        args = _arguments()
        args.defaults = [ast.Constant(None)]
        definition = _function(
            "_run",
            args,
            [
                ast.Try(
                    body=[ast.Return(value)],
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
            ],
        )
        module = ast.Module(body=[definition], type_ignores=[])
        # Execute compiler-owned AST after strict formula validation.
        exec(  # noqa: S102  # nosec B102 - AST is compiler-generated after strict formula validation
            compile(ast.fix_missing_locations(module), "<statline-formula>", "exec"), self.namespace
        )
        return cast(Callable[..., FormulaValue], self.namespace.pop("_run"))

    def fold(self, node: ast.expr) -> ast.expr:
        # Successful context-free calculations only. A failing constant is left
        # executable so an untaken conditional/short-circuit never raises early.
        try:
            value = self.checked(self.expression(node)({}, None))
        except _MATH_ERRORS:
            return node
        return ast.Constant(value)

    def checked_float(self, value: ast.expr) -> ast.expr:
        limit = self.max_abs_value
        if not math.isfinite(limit):
            return _call("_float", value)
        self.serial += 1
        local = f"_checked{self.serial}"
        assigned = ast.NamedExpr(ast.Name(local, ast.Store()), value)
        test = ast.Compare(_call("_abs", assigned), [ast.LtE()], [ast.Constant(limit)])
        return ast.IfExp(test, _name(local), _call("_float", _name(local)))

    def numeric_lookup(self, name: str) -> ast.expr:
        limit = self.max_abs_value
        fallback = _call(
            "_lookup_number",
            _name("_ctx"),
            ast.Constant(name),
        )

        if not math.isfinite(limit):
            return fallback

        self.serial += 1
        local = f"_number{self.serial}"

        get = ast.Call(
            ast.Attribute(_name("_ctx"), "get", ast.Load()),
            [ast.Constant(name), _name("_missing")],
            [],
        )

        assigned = ast.NamedExpr(
            ast.Name(local, ast.Store()),
            get,
        )

        exact_float = ast.Compare(
            _call("_type", assigned),
            [ast.Is()],
            [_name("_float_type")],
        )

        within = ast.Compare(
            _call("_abs", _name(local)),
            [ast.LtE()],
            [ast.Constant(limit)],
        )

        fast = ast.IfExp(
            ast.BoolOp(ast.And(), [exact_float, within]),
            _name(local),
            _call(
                "_number_from_lookup",
                _name(local),
                ast.Constant(name),
                _name("_missing"),
            ),
        )

        # Fused plans construct and own an exact native dictionary.
        # No runtime context-type check is necessary.
        if self._owns_context:
            return fast

        exact_dict = ast.Compare(
            _call("_type", _name("_ctx")),
            [ast.Is()],
            [_name("_dict")],
        )

        return ast.IfExp(exact_dict, fast, fallback)

    def safe_binary(self, op: ast.operator, left: ast.expr, right: ast.expr) -> bool:
        """Only omit the *result* guard when a finite absolute bound proves it.

        Operand validation and original evaluation/rounding order stay intact.
        The bound uses IEEE binary64 operations, not algebraic reassociation.
        """
        limit = self.max_abs_value
        if not math.isfinite(limit):
            return False
        a = (
            abs(float(cast(int | float, left.value)))
            if isinstance(left, ast.Constant) and type(left.value) in (int, float)
            else limit
        )
        b = (
            abs(float(cast(int | float, right.value)))
            if isinstance(right, ast.Constant) and type(right.value) in (int, float)
            else limit
        )
        if isinstance(op, (ast.Add, ast.Sub)):
            bound = a + b
        elif isinstance(op, ast.Mult):
            bound = a * b
        elif isinstance(op, ast.Div) and isinstance(right, ast.Constant) and b != 0:
            bound = a / b
        else:
            return False
        return math.isfinite(bound) and bound <= limit

    def lower(
        self, node: ast.expr, *, allow_memo: bool = True, allow_fold: bool = True
    ) -> ast.expr:
        if isinstance(node, ast.Constant):
            return ast.Constant(node.value)
        if isinstance(node, ast.Name):
            if node.id in self.constants:
                return ast.Constant(self.constants[node.id])
            return _call("_lookup", _name("_ctx"), ast.Constant(node.id))
        mask, versions = self.dependencies(node)
        fold = (
            allow_fold
            and mask == 0
            and not any(
                isinstance(part, ast.Call)
                and isinstance(part.func, ast.Name)
                and part.func.id == "js_fixed"
                for part in ast.walk(node)
            )
        )
        scope = self.memo_scope(node, mask) if allow_memo and not fold else None
        # A maximal invariant is computed once. Do not wrap each of its children.
        child_memo = allow_memo and scope not in (0, 1, 2) and not fold

        def lower(child: ast.expr) -> ast.expr:
            return self.lower(child, allow_memo=child_memo, allow_fold=allow_fold and not fold)

        def number(child: ast.expr) -> ast.expr:
            if isinstance(child, ast.Name) and child.id not in self.constants:
                return self.numeric_lookup(child.id)
            result = lower(child)
            if isinstance(result, ast.Constant) and type(result.value) in (int, float):
                return ast.Constant(float(cast(int | float, result.value)))
            # Numeric operators return checked floats, never bool/int/string.
            if isinstance(child, ast.BinOp) or (
                isinstance(child, ast.UnaryOp) and not isinstance(child.op, ast.Not)
            ):
                return result
            return _call("_number", result)

        result: ast.expr
        if isinstance(node, ast.Attribute):
            result = _call("_field", lower(node.value), ast.Constant(node.attr))
        elif isinstance(node, ast.BinOp):
            left, right = number(node.left), number(node.right)
            if isinstance(node.op, ast.Pow):
                result = _call("_pow", left, right)
            elif isinstance(node.op, ast.Div):
                if self.safe_binary(node.op, left, right):
                    result = ast.BinOp(left, node.op, right)
                else:
                    result = _call("_divide", left, right)
            elif isinstance(node.op, ast.FloorDiv):
                result = _call("_floor_divide", left, right)
            elif isinstance(node.op, ast.Mod):
                result = _call("_modulo", left, right)
            else:
                operation = ast.BinOp(left, node.op, right)
                result = (
                    operation
                    if self.safe_binary(node.op, left, right)
                    else self.checked_float(operation)
                )
        elif isinstance(node, ast.UnaryOp):
            result = (
                ast.UnaryOp(ast.Not(), lower(node.operand))
                if isinstance(node.op, ast.Not)
                else ast.UnaryOp(node.op, number(node.operand))
            )
        elif isinstance(node, ast.BoolOp):
            values = [lower(part) for part in node.values]
            result = _call("_truth_value", values[-1])
            for value in reversed(values[:-1]):
                self.serial += 1
                local = f"_bool{self.serial}"
                test = _call("_truth", ast.NamedExpr(ast.Name(local, ast.Store()), value))
                if isinstance(node.op, ast.And):
                    result = ast.IfExp(test, result, _name(local))
                else:
                    result = ast.IfExp(test, _name(local), result)
            result = _call("_node", result)
        elif isinstance(node, ast.IfExp):
            result = _call(
                "_node", ast.IfExp(lower(node.test), lower(node.body), lower(node.orelse))
            )
        elif isinstance(node, ast.Compare):
            comparisons: list[ast.expr] = []
            previous = lower(node.left)
            for index, (op, item) in enumerate(zip(node.ops, node.comparators)):
                following = lower(item)
                comparison_local: str | None = None
                if index < len(node.ops) - 1:
                    self.serial += 1
                    comparison_local = f"_cmp{self.serial}"
                    following = ast.NamedExpr(ast.Name(comparison_local, ast.Store()), following)
                comparison_function = _COMPARISONS[type(op)]
                ordered = not isinstance(op, (ast.Eq, ast.NotEq))
                name = self.helper(type(op), partial(self.compare, comparison_function, ordered))
                comparisons.append(_call(name, previous, following))
                if comparison_local is not None:
                    previous = _name(comparison_local)
            result = comparisons[0] if len(comparisons) == 1 else ast.BoolOp(ast.And(), comparisons)
        elif isinstance(node, ast.Call):
            assert isinstance(node.func, ast.Name)
            name = node.func.id
            if name in DATASET_FUNCTIONS:
                assert isinstance(node.args[0], ast.Constant)
                result = _call(
                    "_dataset",
                    _name("_ctx"),
                    ast.Constant(DATASET_FUNCTIONS[name]),
                    ast.Constant(str(node.args[0].value).strip().casefold()),
                )
            else:
                helper = self.helper(
                    (name, len(node.args)), self.resolve_call(name, len(node.args))
                )
                result = _call(helper, *(lower(arg) for arg in node.args))
        else:
            # An unlowered validated node violates a compiler invariant.
            raise AssertionError("Validated formula contains an unlowered node")  # noqa: TRY004
        if fold:
            return self.fold(result)
        if scope is not None:
            return self.memo(result, node, scope, versions)
        return result

    def plan(self, sections: list[list[tuple[str, ast.expr]]]) -> PairProgram:
        self._owns_context = True
        body: list[ast.stmt] = [
            _assign("_ctx", _call("_dict", _name("_ctx"))),
            _assign("_result", ast.Dict([], [])),
        ]
        dependencies: list[tuple[str, str]] = []
        for section in sections:
            for _, expression in section:
                self.count_repeats(expression)
        for section_index, section in enumerate(sections):
            for name, node in section:
                mask, _ = self.dependencies(node)
                classification = {
                    0: "constant",
                    _GROUP: "group",
                    _SELF: "self",
                    _SELF | _GROUP: "self",
                    _OTHER: "other",
                    _OTHER | _GROUP: "other",
                }.get(mask, "pairwise")
                dependencies.append((name, classification))
                lowered = self.lower(node)
                evaluation = _assign(
                    "_value", lowered if self.scalar(node) else _call("_checked", lowered)
                )
                handler = ast.ExceptHandler(
                    type=_name("_errors"),
                    name="_error",
                    body=[ast.Expr(_call("_raise_named", ast.Constant(name), _name("_error")))],
                )
                body.append(ast.Try(body=[evaluation], handlers=[handler], orelse=[], finalbody=[]))
                body.append(
                    ast.Assign([_subscript(_name("_ctx"), name, store=True)], _name("_value"))
                )
                if section_index == len(sections) - 1:
                    body.append(
                        ast.Assign(
                            [_subscript(_name("_result"), name, store=True)], _name("_value")
                        )
                    )
                self.serial += 1
                self.bindings[name] = (mask, self.serial)
                if isinstance(lowered, ast.Constant):
                    self.constants[name] = cast(FormulaValue, lowered.value)
                else:
                    self.constants.pop(name, None)
        body.append(ast.Return(_name("_result")))
        definition = _function("_run", _arguments(), body)
        module = ast.Module(body=[definition], type_ignores=[])
        # Execute only the compiler-owned AST for the validated fused plan.
        exec(  # noqa: S102  # nosec B102 - AST is compiler-generated after strict formula validation
            compile(ast.fix_missing_locations(module), "<statline-formula-plan>", "exec"),
            self.namespace,
        )
        run = cast(
            Callable[[Mapping[str, object], Memo | None], dict[str, FormulaValue]],
            self.namespace.pop("_run"),
        )
        return PairProgram(run, self.has_memo, self.symmetric, tuple(dependencies))
