"""Release-candidate regression coverage for dynamic docs and optional portal sources."""

from __future__ import annotations

from gc import isenabled
from pathlib import Path

from fastapi.testclient import TestClient
from pytest import mark
from statline import __version__
from statline.gateway.http.app import app

ROOT = Path(__file__).resolve().parents[1]


def test_rc8_dev0_keeps_python_garbage_collection_disabled() -> None:
    # The existing import-time GC contract is unchanged in this development build.
    assert __version__.startswith("4.0.0rc8.dev0")
    assert not isenabled()


def test_rtfm_serves_branded_live_openapi_reference() -> None:
    client: TestClient = TestClient(app)
    with client:
        response = client.get("/rtfm")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "StatLine" in response.text
    assert 'fetch("/openapi.json"' in response.text
    assert "https://statline.dev/dashboard" in response.text
    assert "<iframe" not in response.text


@mark.skipif(
    not (ROOT / "portal").is_dir(),
    reason="Portal is separately built and excluded from the Python source distribution",
)
def test_portal_has_live_history_rankings_and_crawl_policy() -> None:
    portal = ROOT / "portal"
    assert "User-agent: *" in (portal / "public/robots.txt").read_text()
    assert "Disallow: /dashboard" in (portal / "public/robots.txt").read_text()
    assert "statline.dev/sitemap.xml" in (portal / "public/robots.txt").read_text()
    assert '"/changelog"' in (portal / "lib/sitemap.mjs").read_text()
    changelog = (portal / "components/statline/changelog.tsx").read_text()
    assert '"/releases"' in changelog and '"/tags"' in changelog
    assert "/compare/" in changelog
    assert "ReleaseNotes source={entry.release.body}" in changelog
    markdown = (portal / "components/statline/release-markdown.tsx").read_text()
    assert "lexer(source, { gfm: true, breaks: true })" in markdown
    assert "dangerouslySetInnerHTML" not in markdown
    assert "safeLink(" in markdown
    rank = (portal / "lib/rank-results.ts").read_text()
    assert "row.pri" in rank
    for target in ("live-score.tsx", "playground.tsx"):
        assert "rankedResults" in (portal / "components/statline" / target).read_text()


@mark.skipif(not (ROOT / "portal").is_dir(), reason="Portal sources not distributed")
def test_portal_discovery_source_contract() -> None:
    portal = ROOT / "portal"
    sitemap = (portal / "lib/sitemap.mjs").read_text()
    assert '"/dashboard"' not in sitemap
    assert "new Date()" not in sitemap
    for page in (portal / "app").rglob("page.tsx"):
        path = page.parent.relative_to(portal / "app").as_posix()
        if path == "dashboard":
            assert "index: false" in page.read_text()
            continue
        route = "/" if path == "." else f"/{path}/"
        assert f'canonical: "https://statline.dev{route}"' in page.read_text()
    assert "https://api.statline.dev/openapi.json" in (portal / "public/llms.txt").read_text()
    assert (portal / "public/favicon.ico").read_bytes().startswith(b"\x00\x00\x01\x00")
    schema = (portal / "components/statline/structured-data.tsx").read_text()
    assert '"https://statline.dev/#corporation"' in schema
    assert 'type="application/ld+json"' in schema
    assert "<ProductStructuredData/>" in (portal / "app/page.tsx").read_text()
