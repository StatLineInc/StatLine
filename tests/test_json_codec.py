"""Regression coverage for the Pydantic Core codec's byte and text boundaries."""

from __future__ import annotations

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from pydantic_core import PydanticSerializationError
from statline import __version__
from statline.core import json_codec
from statline.gateway.auth.service import json_canon
from statline.gateway.http.app import app
from statline.gateway.http.json_codec import CoreJSONResponse, CoreJSONRoute


def test_wire_codec_round_trips_unicode_and_compact_json() -> None:
    value = {"name": "café 🏀", "items": [1, 2]}
    response = CoreJSONResponse(value)
    assert response.body == json_codec.dumps(value)
    assert json_codec.loads(bytes(response.body)) == value
    assert response.headers["content-type"] == "application/json"


def test_v1_enrollment_canonical_unicode_escaping() -> None:
    value = {"z": "\x7f", "a": "café 🏀"}
    assert json_canon(value) == b'{"a":"caf\\u00e9 \\ud83c\\udfc0","z":"\\u007f"}'


def test_request_decoder_keeps_the_original_body() -> None:
    local = FastAPI(default_response_class=CoreJSONResponse)
    local.router.route_class = CoreJSONRoute

    @local.post("/echo")
    async def echo(request: Request, body: dict[str, str]) -> dict[str, object]:
        return {"body": body, "raw": (await request.body()).decode("utf-8")}

    client: TestClient = TestClient(local)
    with client:
        raw = b'{ "name": "caf\\u00e9" }'
        response = client.post("/echo", content=raw, headers={"content-type": "application/json"})
        assert response.status_code == 200
        assert json_codec.loads(response.content) == {"body": {"name": "café"}, "raw": raw.decode()}
        invalid = client.post(
            "/echo", content=b'{"name":NaN}', headers={"content-type": "application/json"}
        )
        assert invalid.status_code == 422


def test_gateway_schema_and_error_responses() -> None:
    client: TestClient = TestClient(app)
    with client:
        schema = client.get("/openapi.json")
        assert schema.status_code == 200
        assert json_codec.loads(schema.content)["info"]["version"] == __version__
        assert schema.content == json_codec.dumps(json_codec.loads(schema.content))
        missing = client.get("/this-route-does-not-exist")
        assert missing.status_code == 404
        assert missing.content == b'{"detail":"Not Found"}'


def test_codec_rejects_nonstandard_json_constants() -> None:
    with pytest.raises(json_codec.JSONDecodeError):
        json_codec.loads(b'{"value":NaN}')
    assert json_codec.dumps({"value": float("nan")}) == b'{"value":null}'


@pytest.mark.parametrize(
    "raw",
    [
        b'{"value":Infinity}',
        b'{"value":-Infinity}',
        b'{"value":1e999}',
        b'"\xff"',
        b'{"value":1,}',
        b"{} trailing",
    ],
)
def test_codec_rejects_invalid_input(raw: bytes) -> None:
    with pytest.raises(json_codec.JSONDecodeError):
        json_codec.loads(raw)


def test_codec_sort_and_integer_contract() -> None:
    assert (
        json_codec.dumps({"z": {"b": 1, "a": 2}, "a": 0}, sort_keys=True)
        == b'{"a":0,"z":{"a":2,"b":1}}'
    )
    assert json_codec.dumps(2**64 - 1) == b"18446744073709551615"
    with pytest.raises(PydanticSerializationError):
        json_codec.dumps({"x": 2**64})
