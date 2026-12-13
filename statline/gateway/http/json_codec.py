"""JSON boundaries for the Gateway, backed by orjson."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

import orjson
from fastapi.routing import APIRoute
from starlette.requests import Request
from starlette.responses import JSONResponse, Response


class ORJSONResponse(JSONResponse):
    """Encode responses directly to UTF-8 bytes."""

    def render(self, content: Any) -> bytes:
        return orjson.dumps(content)


class ORJSONRequest(Request):
    """Decode once without modifying the original (potentially signed) body."""

    async def json(self) -> Any:
        if not hasattr(self, "_json"):
            self._json = orjson.loads(await self.body())
        return self._json


class ORJSONRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def route_handler(request: Request) -> Response:
            return await handler(ORJSONRequest(request.scope, request.receive))

        return route_handler
