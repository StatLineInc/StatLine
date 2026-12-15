"""FastAPI application assembly for the StatLine v4 gateway."""

from __future__ import annotations

import sqlite3
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from time import perf_counter
from typing import Any

from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.utils import is_body_allowed_for_status_code
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

try:
    from fastapi import FastAPI
    from fastapi.responses import HTMLResponse
except ModuleNotFoundError as error:
    raise RuntimeError(
        "StatLine Gateway requires optional dependencies. Install with: "
        "pip install 'statline[gateway]'  (or)  pip install -e 'statline[gateway]'"
    ) from error

from statline import __version__
from statline.core.adapters import list_adapters
from statline.gateway.http.discovery import router as discovery_router
from statline.gateway.http.errors import SlapiError, to_http_exception
from statline.gateway.http.json_codec import CoreJSONResponse
from statline.gateway.http.portal import configure_portal_cors
from statline.gateway.http.routes_api import api_router, public_router
from statline.gateway.http.routes_auth import admin_router, auth_router, mod_router
from statline.gateway.http.rtfm import render_reference

_DESCRIPTION = """
StatLine v4 exposes adapters, packaged datasets, and one scoring pipeline.

## Two-step dataset scoring

1. Read CSV data as JSON with `GET /v4/datasets/{dataset}`.
2. Send the returned `rows` to `POST /v4/score` with an adapter.

For server-side convenience, `POST /v4/score` can also receive the packaged
`dataset` path directly. The scorer accepts exactly one of `row`, `rows`, or
`dataset`; raw mapping and PRI calculation are internal stages rather than
separate endpoints.
"""

_TAGS = [
    {"name": "service", "description": "Public discovery and health endpoints."},
    {"name": "adapters", "description": "Cached adapter discovery and metadata."},
    {"name": "datasets", "description": "Packaged CSV datasets exposed as JSON."},
    {"name": "scoring", "description": "Unified raw or mapped scoring pipeline."},
    {"name": "authentication", "description": "Device enrollment and API-key ownership."},
    {"name": "moderation", "description": "Credential and device moderation."},
    {"name": "administration", "description": "Signing, approvals, and cache control."},
]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    # Parse and compile every packaged adapter once before serving traffic.
    list_adapters()
    yield


def _json_error_response(exception: Exception) -> CoreJSONResponse:
    mapped = to_http_exception(exception)
    if isinstance(mapped, tuple):
        status, detail = mapped
    else:
        status = int(getattr(mapped, "status_code", 500))
        detail = getattr(mapped, "detail", "Internal Server Error")
    return CoreJSONResponse(status_code=status, content={"detail": detail})


async def _gateway_error_handler(_request: object, exception: Exception) -> CoreJSONResponse:
    return _json_error_response(exception)


async def _sqlite_error_handler(_request: object, _exception: Exception) -> CoreJSONResponse:
    return CoreJSONResponse(
        status_code=503,
        content={"detail": "Gateway storage is temporarily unavailable"},
    )


async def _http_error_handler(_request: Request, exception: StarletteHTTPException) -> Response:
    if not is_body_allowed_for_status_code(exception.status_code):
        return Response(status_code=exception.status_code, headers=exception.headers)
    return CoreJSONResponse(
        status_code=exception.status_code,
        content={"detail": exception.detail},
        headers=exception.headers,
    )


async def _validation_error_handler(
    _request: Request, exception: RequestValidationError
) -> CoreJSONResponse:
    return CoreJSONResponse(
        status_code=422, content={"detail": jsonable_encoder(exception.errors())}
    )


app = FastAPI(
    title="StatLine API",
    summary="Adapter-driven dataset scoring",
    description=_DESCRIPTION,
    version=__version__,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    openapi_tags=_TAGS,
    lifespan=lifespan,
    default_response_class=CoreJSONResponse,
    swagger_ui_parameters={
        "defaultModelsExpandDepth": 1,
        "displayRequestDuration": True,
        "filter": True,
        "tryItOutEnabled": True,
    },
    exception_handlers={
        StarletteHTTPException: _http_error_handler,
        RequestValidationError: _validation_error_handler,
        SlapiError: _gateway_error_handler,
        FileNotFoundError: _gateway_error_handler,
        KeyError: _gateway_error_handler,
        TypeError: _gateway_error_handler,
        ValueError: _gateway_error_handler,
        sqlite3.Error: _sqlite_error_handler,
    },
)

# FastAPI registers its OpenAPI route independently of default_response_class.
# Replace only its response encoder, retaining root_path handling and schema generation.
for _route in app.routes:
    if isinstance(_route, Route) and _route.path == app.openapi_url:
        break
else:
    raise RuntimeError("OpenAPI route was not registered")


async def _core_json_openapi(request: Request) -> CoreJSONResponse:
    # The framework endpoint prepares the schema, including root_path servers.
    # Generate the schema directly to avoid a second serialization pass.
    root_path = request.scope.get("root_path", "").rstrip("/")
    if (
        root_path
        and app.root_path_in_servers
        and not any(server.get("url") == root_path for server in app.servers)
    ):
        app.servers.insert(0, {"url": root_path})
    return CoreJSONResponse(app.openapi())


# Keep the existing route order and name so Swagger/ReDoc links still resolve.
app.router.routes[app.router.routes.index(_route)] = Route(
    _route.path, _core_json_openapi, name=_route.name, include_in_schema=False
)

app.add_middleware(
    GZipMiddleware,
    minimum_size=512,
    compresslevel=6,
)


@app.get("/rtfm", include_in_schema=False)
def styled_reference() -> HTMLResponse:
    """Serve the branded dynamic OpenAPI reference."""
    return HTMLResponse(render_reference(), headers={"Cache-Control": "no-store"})


configure_portal_cors(app)


@app.middleware("http")
async def server_timing_middleware(
    request: Any,
    call_next: Callable[[Any], Awaitable[Any]],
) -> Any:
    """Expose end-to-end origin processing time without changing response bodies."""
    started = perf_counter()
    response = await call_next(request)
    elapsed_ms = (perf_counter() - started) * 1000.0
    response.headers["Server-Timing"] = f"app;dur={elapsed_ms:.2f}"
    return response


app.include_router(discovery_router)
app.include_router(public_router)
app.include_router(api_router)
app.include_router(auth_router)
app.include_router(mod_router)
app.include_router(admin_router)


__all__ = ["app"]
