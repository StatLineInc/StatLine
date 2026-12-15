"""Compiler-owned AST construction and side-effect-safe memo helpers."""

from __future__ import annotations

import ast
import sys
from typing import cast

from statline.core.formula.errors import FormulaError
from statline.core.formula.types import Memo


def plain_snapshot(value: object) -> bool:
    """Recognize bounded pure-data snapshots without invoking user code."""
    scalar_types = (int, float, str, bool, type(None))
    if type(value) in scalar_types:
        return True
    if type(value) is not dict:
        return False
    pending: list[tuple[object, int]] = [(value, 0)]
    budget = 4096
    while pending:
        item, depth = pending.pop()
        budget -= 1
        if budget < 0:
            return False
        if type(item) in scalar_types:
            continue
        if type(item) is not dict or depth >= 24:
            return False
        mapping = cast(dict[object, object], item)
        if len(mapping) > budget - len(pending):
            return False
        for key, child in mapping.items():
            if type(key) is not str:
                return False
            pending.append((child, depth + 1))
    return True


def truth_value(value: object) -> object:
    # The strict interpreter tests the final operand's truthiness too.
    bool(value)
    return value


def store(caches: Memo | None, scope: int, slot: int, value: object) -> object:
    if caches is not None:
        caches[scope][slot] = value
    return value


def raise_math(error: Exception) -> None:
    raise FormulaError(f"Math evaluation failed: {error}") from error


def raise_named(name: str, error: Exception) -> None:
    if isinstance(error, FormulaError):
        raise FormulaError(f"variables.{name}: {error}") from error
    try:
        raise FormulaError(f"Math evaluation failed: {error}") from error
    except FormulaError as wrapped:
        raise FormulaError(f"variables.{name}: {wrapped}") from wrapped


def name(name: str) -> ast.Name:
    return ast.Name(id=name, ctx=ast.Load())


def assign(name: str, value: ast.expr) -> ast.Assign:
    return ast.Assign(targets=[ast.Name(id=name, ctx=ast.Store())], value=value)


def call(func_name: str, *args: ast.expr) -> ast.Call:
    return ast.Call(func=name(func_name), args=list(args), keywords=[])


def subscript(value: ast.expr, key: int | str, *, store: bool = False) -> ast.Subscript:
    return ast.Subscript(
        value=value, slice=ast.Constant(key), ctx=ast.Store() if store else ast.Load()
    )


def arguments() -> ast.arguments:
    return ast.arguments(
        posonlyargs=[],
        args=[ast.arg(arg="_ctx"), ast.arg(arg="_caches")],
        kwonlyargs=[],
        kw_defaults=[],
        defaults=[],
    )


def path(node: ast.expr) -> tuple[str, ...] | None:
    if isinstance(node, ast.Name):
        return (node.id,)
    if isinstance(node, ast.Attribute):
        base = path(node.value)
        if base is not None:
            return (*base, node.attr)
    return None


def function(name: str, args: ast.arguments, body: list[ast.stmt]) -> ast.FunctionDef:
    result = ast.FunctionDef(
        name=name, args=args, body=body, decorator_list=[], returns=None, type_comment=None
    )
    if sys.version_info >= (3, 12):
        result.type_params = []
    return result
