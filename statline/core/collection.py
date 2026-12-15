"""Schedule cyclic collection at synchronous scoring boundaries."""

from __future__ import annotations

import gc
from collections.abc import Callable, Generator
from contextlib import contextmanager, nullcontext
from functools import wraps
from threading import RLock, local
from typing import ParamSpec, TypeVar, cast

from statline.core.types.timing import StageTimes

_P = ParamSpec("_P")
_R = TypeVar("_R")
_worker = local()
_gate = RLock()
_active = 0
_restore_auto = False
_sweeps = 0


def collect() -> None:
    # Most runs only need a nursery sweep. Periodically reclaim promoted cycles
    # without scanning the entire process on every small request.
    global _sweeps
    _sweeps = (_sweeps + 1) % 1024
    generation = 2 if not _sweeps else 1 if _sweeps % 32 == 0 else 0
    gc.collect(generation)


@contextmanager
def scoring_run(timing: StageTimes | None = None) -> Generator[None, None, None]:
    """Share a sweep across nested calls and overlapping gateway workers."""
    global _active, _restore_auto
    if getattr(_worker, "scoring", False):
        yield
        return
    with _gate:
        if not _active:
            _restore_auto = gc.isenabled()
            if _restore_auto:
                gc.disable()
        _active += 1
    _worker.scoring = True
    try:
        yield
    finally:
        try:
            # Do not admit another scorer during a process-wide collection.
            with _gate:
                _active -= 1
                if not _active:
                    try:
                        with timing.stage("gc_collect") if timing else nullcontext():
                            collect()
                    finally:
                        if _restore_auto:
                            gc.enable()
        finally:
            _worker.scoring = False


def managed_scoring(function: Callable[_P, _R]) -> Callable[_P, _R]:
    """Wrap a scorer with an optional keyword-only timing argument."""

    @wraps(function)
    def run(*args: _P.args, **kwargs: _P.kwargs) -> _R:
        if getattr(_worker, "scoring", False):
            return function(*args, **kwargs)
        with scoring_run(cast(StageTimes | None, kwargs.get("timing"))):
            return function(*args, **kwargs)

    return run
