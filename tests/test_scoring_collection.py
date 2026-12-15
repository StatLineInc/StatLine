"""Scoring boundaries must protect complete batches from process-wide GC."""

import gc
import weakref
from concurrent.futures import ThreadPoolExecutor

import pytest
from statline import load_adapter, load_dataset, score_batch
from statline.app.cli import main as cli
from statline.core import collection
from statline.core.scoring import calculate_pri
from statline.core.types.timing import StageTimes
from statline.gateway.adapters.scoring import score_rows


def test_batch_collects_unreachable_cycle_after_scoring() -> None:
    class Node:
        link: "Node | None" = None

    node = Node()
    node.link = node
    reference = weakref.ref(node)
    del node
    assert reference() is not None
    score_batch("sample.players", [{}])
    assert reference() is None
    assert not gc.isenabled()


def test_row_caps_collect_once_after_all_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []
    monkeypatch.setattr(collection, "collect", lambda: calls.append(1))
    rows = load_dataset("SAMPLE/sample_players.csv", limit=3)
    times = StageTimes()
    _, _, results = score_rows("sample.players", rows, caps_mode="row", timing=times)
    stages = [name for name, _ in times.items]
    assert len(results) == stages.count("score_rows") == 3
    assert stages[-1] == "gc_collect"
    assert calls == [1]

    monkeypatch.setattr(cli, "_mode", "local")
    local = cli.api_pri_batch("sample.players", rows, None, None, caps_mode="clamps")
    assert [r["scores"] for r in local] == [r["scores"] for r in results]
    assert calls == [1, 1]
    filtered = cli.api_pri_batch(
        "sample.players", rows, None, {"team": "absent"}, caps_mode="clamps"
    )
    assert filtered == []
    assert calls == [1, 1, 1]


def test_failed_run_restores_explicit_host_policy() -> None:
    adapter = load_adapter("sample.players")
    times = StageTimes()
    try:
        gc.enable()
        with pytest.raises(KeyError, match="missing required metrics"):
            calculate_pri({}, adapter, timing=times)
        assert gc.isenabled()
        assert times.items[-1][0] == "gc_collect"
    finally:
        gc.disable()


def test_overlapping_workers_defer_until_idle(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []
    monkeypatch.setattr(collection, "collect", lambda: calls.append(1))
    with ThreadPoolExecutor(max_workers=1) as pool:
        with collection.scoring_run():
            pool.submit(score_batch, "sample.players", [{}]).result(timeout=5)
            assert not calls
        assert calls == [1]


def test_manual_generation_schedule(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []
    monkeypatch.setattr(collection, "_sweeps", 0)
    monkeypatch.setattr(gc, "collect", calls.append)
    for _ in range(1024):
        collection.collect()
    assert calls.count(0) == 992
    assert calls.count(1) == 31
    assert calls[-1] == 2
