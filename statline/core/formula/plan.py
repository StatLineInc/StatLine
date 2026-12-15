"""Compiled formula plan and request-scoped pairwise memo state."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from statline.core.formula._lowering import plain_snapshot
from statline.core.formula.types import FormulaValue, Memo


class PairProgram:
    """Immutable compiled plan; mutable memo state belongs to each invocation/group."""

    def __init__(
        self,
        run: Callable[[Mapping[str, object], Memo | None], dict[str, FormulaValue]],
        has_memo: bool,
        symmetric: bool,
        dependencies: tuple[tuple[str, str], ...],
    ) -> None:
        self.run = run
        self.has_memo = has_memo
        self.symmetric = symmetric
        self.dependencies = dependencies

    def session(self, members: list[dict[str, object]]) -> PairSession:
        return PairSession(self, members)


class PairSession:
    """Lazy first-use memoization preserves traversal and first-error ordering."""

    def __init__(self, program: PairProgram, members: list[dict[str, object]]) -> None:
        self.program = program
        self.members = members
        self.enabled = program.has_memo and all(plain_snapshot(member) for member in members)
        self.group: dict[int, object] = {}
        self.self_cache: list[dict[int, object]] = [{} for _ in members] if self.enabled else []
        self.other_cache: list[dict[int, object]] = [{} for _ in members] if self.enabled else []
        self.mirrors: dict[tuple[int, int], dict[int, object]] = {}

    def evaluate(self, left: int, right: int) -> dict[str, FormulaValue]:
        scope: dict[str, object] = {
            "self": self.members[left],
            "other": self.members[right],
            "count": len(self.members),
        }
        caches: Memo | None = None
        if self.enabled:
            mirrored: dict[int, object] = {}
            if self.program.symmetric:
                key = (left, right) if left < right else (right, left)
                # Drop the reverse cache after its final use; no persistent pair data.
                if left < right:
                    # Symmetry is opportunistic: memory remains bounded even
                    # for requests with an explicitly enlarged comparison cap.
                    if len(self.mirrors) < 4096:
                        mirrored = self.mirrors.setdefault(key, {})
                else:
                    mirrored = self.mirrors.pop(key, {})
            caches = (self.group, self.self_cache[left], self.other_cache[right], {}, mirrored)
        return self.program.run(scope, caches)
