"""Gateway storage definitions."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ScopeConfig:
    scope: str
    last_sync_ts: int | None


class ScopeSyncError(RuntimeError):
    """Recoverable failure reported by a scope synchronization integration."""


__all__ = ["ScopeConfig", "ScopeSyncError"]
