"""Public web discovery metadata for the Gateway."""

from __future__ import annotations

from typing import cast
from xml.etree import ElementTree as ET

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse, RedirectResponse, Response

from statline.core import json_codec

CANONICAL_ORIGIN = "https://api.statline.dev"
router = APIRouter(include_in_schema=False)

ROBOTS = f"User-agent: *\nAllow: /\n\nSitemap: {CANONICAL_ORIGIN}/sitemap.xml\n"

LLMS = f"""# StatLine API

> Adapter-driven analytics and scoring API operated by StatLine, Inc.

The Gateway exposes adapter and dataset discovery, statistical evaluation,
and scoring. Protected operations require applicable authorization.

## Documentation

- [API index]({CANONICAL_ORIGIN}/): Gateway entry point.
- [Live reference]({CANONICAL_ORIGIN}/rtfm): Branded OpenAPI reference.
- [Swagger UI]({CANONICAL_ORIGIN}/docs): Interactive API documentation.
- [OpenAPI specification]({CANONICAL_ORIGIN}/openapi.json): Machine-readable contract.
- [Product portal](https://statline.dev/): StatLine sports analytics website.
"""


def _build_sitemap() -> bytes:
    root = ET.Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")

    for path in ("/", "/rtfm"):
        entry = ET.SubElement(root, "url")
        ET.SubElement(entry, "loc").text = f"{CANONICAL_ORIGIN}{path}"

    return cast(
        bytes,
        ET.tostring(root, encoding="utf-8", xml_declaration=True),
    )


SITEMAP = _build_sitemap()


def api_metadata(path: str) -> str:
    """Return canonical and structured metadata for a public Gateway HTML page."""
    if path not in ("/", "/rtfm"):
        raise ValueError("Unsupported Gateway metadata page")
    schema = {
        "@context": "https://schema.org",
        "@type": "WebAPI",
        "@id": f"{CANONICAL_ORIGIN}/#api",
        "name": "StatLine API",
        "url": f"{CANONICAL_ORIGIN}/",
        "description": "Adapter-driven analytics and scoring API.",
        "documentation": f"{CANONICAL_ORIGIN}/rtfm",
        "provider": {
            "@type": "Corporation",
            "@id": "https://statline.dev/#corporation",
            "name": "StatLine, Inc.",
        },
    }
    data = json_codec.dumps(schema, ensure_ascii=True).decode("utf-8").replace("<", "\\u003c")
    return (
        f'<link rel="canonical" href="{CANONICAL_ORIGIN}{path}">'
        '<link rel="icon" type="image/png" href="https://statline.dev/favicon.png">'
        '<meta name="description" content="StatLine adapter-driven analytics and scoring API.">'
        f'<script type="application/ld+json">{data}</script>'
    )


@router.get("/robots.txt", response_class=PlainTextResponse)
def robots() -> PlainTextResponse:
    return PlainTextResponse(ROBOTS)


@router.get("/sitemap.xml")
def sitemap() -> Response:
    return Response(SITEMAP, media_type="application/xml")


@router.get("/llms.txt", response_class=PlainTextResponse)
def llms() -> PlainTextResponse:
    return PlainTextResponse(LLMS)


@router.get("/favicon.ico", response_class=RedirectResponse)
def favicon() -> RedirectResponse:
    return RedirectResponse("https://statline.dev/favicon.ico", status_code=307)
