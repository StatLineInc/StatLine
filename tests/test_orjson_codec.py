"""Regression coverage for the orjson migration's byte and text boundaries."""

from __future__ import annotations

import orjson
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from statline import __version__
from statline.gateway.auth.service import json_canon
from statline.gateway.http.app import app
from statline.gateway.http.json_codec import ORJSONResponse, ORJSONRoute


def test_wire_codec_round_trips_unicode_and_compact_json() -> None:
    value = {"name": "café 🏀", "items": [1, 2]}
    response = ORJSONResponse(value)
    assert response.body == orjson.dumps(value)
    assert orjson.loads(response.body) == value
    assert response.headers["content-type"] == "application/json"


def test_v1_enrollment_canonical_unicode_escaping() -> None:
    value = {"z": "\x7f", "a": "café 🏀"}
    assert json_canon(value) == b'{"a":"caf\\u00e9 \\ud83c\\udfc0","z":"\\u007f"}'


def test_request_decoder_keeps_the_original_body() -> None:
    local = FastAPI(default_response_class=ORJSONResponse)
    local.router.route_class = ORJSONRoute

    @local.post("/echo")
    async def echo(request: Request, body: dict[str, str]) -> dict[str, object]:
        return {"body": body, "raw": (await request.body()).decode("utf-8")}

    client: TestClient = TestClient(local)
    with client:
        raw = b'{ "name": "caf\\u00e9" }'
        response = client.post("/echo", content=raw, headers={"content-type": "application/json"})
        assert response.status_code == 200
        assert orjson.loads(response.content) == {"body": {"name": "café"}, "raw": raw.decode()}
        invalid = client.post(
            "/echo", content=b'{"name":NaN}', headers={"content-type": "application/json"}
        )
        assert invalid.status_code == 422


def test_gateway_schema_and_error_responses() -> None:
    client: TestClient = TestClient(app)
    with client:
        schema = client.get("/openapi.json")
        assert schema.status_code == 200
        assert orjson.loads(schema.content)["info"]["version"] == __version__
        assert schema.content == orjson.dumps(orjson.loads(schema.content))
        missing = client.get("/this-route-does-not-exist")
        assert missing.status_code == 404
        assert missing.content == b'{"detail":"Not Found"}'


def test_orjson_rejects_nonstandard_json_constants() -> None:
    with pytest.raises(orjson.JSONDecodeError):
        orjson.loads(b'{"value":NaN}')
    assert orjson.dumps({"value": float("nan")}) == b'{"value":null}'
