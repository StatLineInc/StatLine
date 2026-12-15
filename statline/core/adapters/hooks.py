"""Adapter hook registry functions."""

from __future__ import annotations

from statline.core.types.adapters import AdapterHooks, NoOpHooks

_HOOKS: dict[str, AdapterHooks] = {}


def register(key: str, hooks: AdapterHooks) -> None:
    """Register hooks for an adapter key, case-insensitively."""
    _HOOKS[key.lower()] = hooks


def get_registered(key: str) -> AdapterHooks | None:
    """Return registered hooks without constructing a fallback."""
    return _HOOKS.get(key.lower())


def get(key: str) -> AdapterHooks:
    """Return registered hooks or a fresh no-op implementation."""
    hooks = _HOOKS.get(key.lower())
    return hooks if hooks is not None else NoOpHooks()


def available() -> dict[str, AdapterHooks]:
    """Return a shallow copy of the current registry."""
    return dict(_HOOKS)


def clear() -> None:
    """Clear all registered hooks."""
    _HOOKS.clear()


__all__ = [
    "available",
    "clear",
    "get",
    "get_registered",
    "register",
]
