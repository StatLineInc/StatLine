"""JSON boundaries for the Gateway, backed by json_codec."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

from fastapi.routing import APIRoute
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from statline.core import json_codec


class CoreJSONResponse(JSONResponse):
    """Encode responses directly to UTF-8 bytes."""

    def render(self, content: Any) -> bytes:
        return json_codec.dumps(content)


class CoreJSONRequest(Request):
    """Decode once without modifying the original (potentially signed) body."""

    async def json(self) -> Any:
        if not hasattr(self, "_json"):
            self._json = json_codec.loads(await self.body())
        return self._json


class CoreJSONRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def route_handler(request: Request) -> Response:
            return await handler(CoreJSONRequest(request.scope, request.receive))

        return route_handler
