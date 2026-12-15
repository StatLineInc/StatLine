"""HTTP wire contracts and CLI consumption of real gateway responses."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from statline import __version__, list_adapters
from statline.app.cli.main import SLAPIResponseError, score_response_data
from statline.gateway.auth.types import Principal
from statline.gateway.http import resources
from statline.gateway.http.app import app
from statline.gateway.http.dependencies import principal_dependency


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setitem(
        app.dependency_overrides,
        principal_dependency,
        lambda: Principal("test", "test", "", "", {"userbase"}),
    )
    client: TestClient = TestClient(app)
    with client:
        yield client


def test_catalog_preserves_fractional_timing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = {**resources.adapter_cache_info(), "last_rebuild_ms": 12.375}
    monkeypatch.setattr(resources, "adapter_cache_info", lambda: cache)
    response = client.get("/v4/adapters")
    assert response.status_code == 200
    catalog = response.json()
    assert catalog["cache"] == cache
    assert [item["key"] for item in catalog["adapters"]] == list_adapters()
    assert client.get("/v4/health").json() == {
        "ok": True,
        "version": __version__,
        "adapters": len(list_adapters()),
    }
    for item in catalog["adapters"]:
        detail = client.get("/v4/adapters/" + item["key"])
        assert detail.status_code == 200
        assert detail.json().items() >= item.items()


def test_single_score_wire_contract(client: TestClient) -> None:
    response = client.post(
        "/v4/score",
        json={
            "adapter": "sample.players",
            "row": {"PLAYER": "Example"},
            "output": {"show_components": False, "show_buckets": False},
        },
    )
    assert response.status_code == 200
    expected = {
        "source_index": 0,
        "source_id": "Example",
        "primary_profile": "PRI",
        "pri": 40,
        "pri_alt": 40,
        "pri_w": 55,
        "pri_w_alt": 55,
        "scores": {"PRI": 40, "PRI-ALT": 40, "PRI-W": 55, "PRI-W-ALT": 55},
    }
    assert response.json() == {
        "adapter": "sample.players",
        "adapter_version": "4.0.0",
        "source": {"kind": "row", "dataset": None},
        "input_count": 1,
        "mapped_count": 1,
        "scored_count": 1,
        "results": [expected],
        "mapped": None,
    }
    assert score_response_data(response.json(), one=True) == expected


def test_dataset_compact_and_mapped_round_trip(client: TestClient) -> None:
    page = client.get("/v4/datasets/SAMPLE/sample_players.csv?limit=2").json()
    assert page["count"] == 2 and page["has_more"]
    body = {"adapter": "sample.players", "rows": page["rows"], "include_mapped": True}
    legacy = client.post("/v4/score", json=body).json()
    compact = client.post(
        "/v4/score",
        json={
            "adapter": body["adapter"],
            "dataset": page["dataset"],
            "dataset_limit": 2,
            "response_format": "compact",
            "include_mapped": True,
        },
    ).json()
    assert compact["source"] == {"kind": "dataset", "dataset": page["dataset"]}
    assert compact["response_format"] == "compact" and compact["shared"]
    assert score_response_data(compact, one=False) == legacy["results"]
    mapped = score_response_data(compact, one=False, mapped=True)
    assert mapped == legacy["mapped"]
    replay = client.post("/v4/score", json={**body, "input_kind": "mapped", "rows": mapped})
    assert replay.status_code == 200
    assert [r["scores"] for r in replay.json()["results"]] == [
        r["scores"] for r in legacy["results"]
    ]


def test_error_responses(client: TestClient) -> None:
    missing = client.post("/v4/score", json={"adapter": "unknown", "rows": []})
    assert missing.status_code == 404
    assert missing.json() == {"detail": "Unknown adapter: unknown"}
    conflict = client.post("/v4/score", json={"adapter": "sample.players", "row": {}, "rows": []})
    assert conflict.status_code == 422
    assert "exactly one" in conflict.json()["detail"][0]["msg"]
    invalid = client.post(
        "/v4/score", json={"adapter": "sample.players", "input_kind": "mapped", "row": {}}
    )
    assert invalid.status_code == 400
    assert invalid.json()["detail"]["message"] == "Could not score input"


MALFORMED_BODIES: list[Any] = [
    None,
    [],
    {},
    {"results": None},
    {"results": [1]},
    {"results": [], "scored_count": 1},
    {"results": [{}], "shared": []},
]


@pytest.mark.parametrize(
    "body",
    MALFORMED_BODIES,
    ids=[
        "none",
        "list",
        "empty-object",
        "null-results",
        "invalid-result",
        "count-mismatch",
        "invalid-shared",
    ],
)
def test_malformed_score_is_not_a_filtered_result(body: Any) -> None:
    with pytest.raises(SLAPIResponseError):
        score_response_data(body, one=False)


def test_pairwise_response(client: TestClient) -> None:
    response = client.post(
        "/v4/pairwise",
        json={
            "adapter": "example.pairwise_elo",
            "a": [{"id": i, "finishPosition": i, "teamId": i} for i in (1, 2)],
            "b": [{"id": i, "eloScore": 1000, "roundsPlayed": 0} for i in (1, 2)],
        },
    )
    assert response.status_code == 200
    assert response.json() == {
        "adapter": "example.pairwise_elo",
        "adapter_version": "1.0.0",
        "new_count": 2,
        "previous_count": 2,
        "results": [
            {"playerId": 1, "oldElo": 1000, "newElo": 1024, "eloChange": 24.0},
            {"playerId": 2, "oldElo": 1000, "newElo": 976, "eloChange": -24.0},
        ],
    }
