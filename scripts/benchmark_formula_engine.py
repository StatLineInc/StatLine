"""Benchmark SFE and Relate using identical fixtures in two source checkouts.

Run with the same Python environment for both checkouts:
    python scripts/benchmark_formula_engine.py --baseline ../StatLine-dev0

Cold compilation uses a fresh engine (the parser's process cache is warm).
Hashes cover result values, not release metadata. Timings are median wall time
per operation, with a warm-up and explicit garbage collection between samples.
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import platform
import statistics
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path


def benchmark(source: Path, repeats: int) -> None:
    sys.path.insert(0, str(source))
    from statline import load_adapter, score_batch
    from statline.core import json_codec
    from statline.core.adapters.load import load_spec
    from statline.core.formula import StatLineFormulaEngine
    from statline.core.relate.engine import score_pairwise
    from statline.core.relate.native import score_native_pairwise

    expression = "16 + 32 * exp(-0.15 * abs(x)) + max(1, x / 4)"
    context = {"x": 17.25}
    engine = StatLineFormulaEngine()
    scalar = engine.compile(expression)
    variables = {"a": "sqrt(x * x + 1)", "b": "a + exp(-x / 8)", "c": "a * b + a"}
    plan = engine.compile_variables(variables)
    a = [
        {"id": str(i), "finishPosition": i + 1, "teamId": str(i % 4), "race_id": "r"}
        for i in range(100)
    ]
    b = [{"id": str(i), "eloScore": 1200 + i * 7, "roundsPlayed": i + 1} for i in range(100)]
    native = load_spec(source / "examples/native_pairwise_v1/pairwise-elo.yaml").native_pairwise
    assert native is not None
    grouped = load_spec(source / "examples/pairwise_race/race_elo.yaml")
    adapter = load_adapter("sample.players")
    rows = [
        {
            "GP": 5 + i % 20,
            "PPG": 10 + i % 20,
            "RPG": 4,
            "APG": 3,
            "SPG": 1,
            "BPG": 1,
            "TPG": 2,
            "FGMPG": 4,
            "FGAPG": 8,
            "3PMPG": 1,
            "3PAPG": 3,
            "WIN": 2,
            "LOSS": 1,
        }
        for i in range(250)
    ]
    cases: list[tuple[str, int, Callable[[], object]]] = [
        ("cold_compile", 100, lambda: StatLineFormulaEngine().compile(expression)),
        ("cache_hit", 50000, lambda: engine.compile(expression)),
        ("scalar", 10000, lambda: scalar(context)),
        ("variable_plan", 4000, lambda: plan(context)),
        ("batch_score_250", 3, lambda: score_batch(adapter, rows)),
        ("native_pairwise_100", 1, lambda: score_native_pairwise(native, a, b)),
        ("grouped_pairwise_100", 1, lambda: score_pairwise(grouped, old=b, new=a)),
    ]
    print(f"Python {platform.python_version()} | {platform.platform()}", flush=True)
    print(f"Source: {source}", flush=True)
    print(f"{'workload':25} {'median (us)':>14} {'SHA256 prefix':>18}", flush=True)
    for name, iterations, run in cases:
        result = run()
        timings: list[float] = []
        for _ in range(repeats):
            gc.collect()
            start = time.perf_counter_ns()
            for _ in range(iterations):
                run()
            timings.append((time.perf_counter_ns() - start) / iterations / 1000)
        digest = (
            "-"
            if callable(result)
            else hashlib.sha256(json_codec.dumps(result, sort_keys=True)).hexdigest()[:16]
        )
        print(f"{name:25} {statistics.median(timings):14.3f} {digest:>18}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--repeats", type=int, default=5)
    options = parser.parse_args()
    if options.repeats < 1:
        parser.error("--repeats must be positive")
    source: Path = options.source.resolve()
    if options.baseline is not None:
        baseline: Path = options.baseline.resolve()
        # Separate processes prevent imports, compiled caches and event state from leaking.
        for root in (baseline, source):
            subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--source",
                    str(root),
                    "--repeats",
                    str(options.repeats),
                ],
                cwd=root,
                check=True,
            )
    else:
        benchmark(source, options.repeats)


if __name__ == "__main__":
    main()
