"""Shared helpers for discovery engine tests (fixtures, settings, mock clients)."""

from __future__ import annotations

from pathlib import Path

import httpx

from app.core.config import Settings

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "discovery"


def load_fixture(name: str) -> str:
    """Read one local discovery fixture as UTF-8 text."""
    return (FIXTURES_DIR / name).read_text(encoding="utf-8")


def make_settings(**overrides: object) -> Settings:
    """Build an isolated Settings object without reading real environment values."""
    values: dict[str, object] = {
        "app_env": "test",
        "discovery_enabled": True,
        "discovery_catalog_urls": [],
        "discovery_request_timeout_seconds": 5.0,
        "discovery_max_candidates_per_query": 100,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def html_response(text: str, status_code: int = 200) -> httpx.Response:
    """Return a MockTransport response with an HTML content type."""
    return httpx.Response(status_code, text=text, headers={"content-type": "text/html; charset=utf-8"})


def json_response(text: str, status_code: int = 200) -> httpx.Response:
    """Return a MockTransport response with a JSON content type."""
    return httpx.Response(status_code, text=text, headers={"content-type": "application/json; charset=utf-8"})


def mock_client(handler) -> httpx.AsyncClient:
    """Create an AsyncClient backed by httpx.MockTransport (no real network)."""
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))
