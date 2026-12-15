"""Regression tests for public Gateway search metadata."""

import re
from xml.etree import ElementTree as ET

from fastapi.testclient import TestClient
from statline.core import json_codec
from statline.gateway.http.app import app


def test_gateway_discovery_resources() -> None:
    client: TestClient = TestClient(app)
    with client:
        robots = client.get("/robots.txt")
        sitemap = client.get("/sitemap.xml")
        llms = client.get("/llms.txt")
        spec = client.get("/openapi.json").json()
        favicon = client.get("/favicon.ico", follow_redirects=False)
    assert robots.status_code == sitemap.status_code == llms.status_code == 200
    assert robots.headers["content-type"].startswith("text/plain")
    assert "Sitemap: https://api.statline.dev/sitemap.xml" in robots.text
    assert sitemap.headers["content-type"].startswith("application/xml")
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    urls = ET.fromstring(sitemap.content).findall("s:url/s:loc", ns)
    assert [url.text for url in urls] == [
        "https://api.statline.dev/",
        "https://api.statline.dev/rtfm",
    ]
    assert llms.headers["content-type"].startswith("text/plain")
    assert "https://api.statline.dev/openapi.json" in llms.text
    assert favicon.status_code == 307
    assert favicon.headers["location"] == "https://statline.dev/favicon.ico"
    for path in ("/robots.txt", "/sitemap.xml", "/llms.txt", "/favicon.ico"):
        assert path not in spec["paths"]


def test_gateway_html_metadata_preserves_json_index() -> None:
    client: TestClient = TestClient(app)
    with client:
        assert client.get("/").json()["name"] == "StatLine API"
        for path in ("/", "/rtfm"):
            response = client.get(path, headers={"Accept": "text/html"})
            assert response.status_code == 200
            assert f'href="https://api.statline.dev{path}"' in response.text
            match = re.search(r'<script type="application/ld\+json">(.*?)</script>', response.text)
            assert match is not None
            schema = json_codec.loads(match.group(1))
            assert schema["@type"] == "WebAPI"
            assert schema["provider"]["name"] == "StatLine, Inc."
            assert schema["provider"]["@id"] == "https://statline.dev/#corporation"
