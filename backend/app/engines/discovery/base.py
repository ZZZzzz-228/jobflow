"""Shared source protocol and safe HTTP fetching for the discovery engine."""

from __future__ import annotations

from abc import ABC, abstractmethod

import httpx

from app.core.logging import get_logger
from app.engines.contracts import DiscoveredCandidate

logger = get_logger(__name__)

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
DEFAULT_HEADERS: dict[str, str] = {
    "User-Agent": DEFAULT_USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
}


class DiscoverySource(ABC):
    """Base class for one legal public discovery source."""

    name: str = "source"

    @abstractmethod
    async def search(
        self,
        query: str,
        client: httpx.AsyncClient,
        limit: int,
    ) -> list[DiscoveredCandidate]:
        """Return at most ``limit`` candidates discovered for ``query``."""


async def fetch_response(
    client: httpx.AsyncClient,
    url: str,
    *,
    source_name: str,
    headers: dict[str, str] | None = None,
) -> httpx.Response | None:
    """GET ``url`` and return a 2xx response, or None on any network/HTTP failure."""
    try:
        response = await client.get(url, headers=headers, follow_redirects=True)
    except httpx.HTTPError as exc:
        logger.warning(
            "Discovery source %s: request to %s failed (%s)",
            source_name,
            url,
            exc.__class__.__name__,
        )
        return None
    except Exception as exc:  # defensive: one broken source must never break discovery
        logger.warning(
            "Discovery source %s: unexpected error for %s (%s)",
            source_name,
            url,
            exc.__class__.__name__,
        )
        return None
    if not (200 <= response.status_code < 300):
        logger.info("Discovery source %s: %s returned HTTP %s", source_name, url, response.status_code)
        return None
    return response


async def fetch_text(
    client: httpx.AsyncClient,
    url: str,
    *,
    source_name: str,
    headers: dict[str, str] | None = None,
) -> str | None:
    """GET ``url`` and return response text, or None if unavailable/empty."""
    response = await fetch_response(client, url, source_name=source_name, headers=headers)
    if response is None:
        return None
    try:
        text = response.text
    except Exception as exc:
        logger.warning(
            "Discovery source %s: cannot decode response from %s (%s)",
            source_name,
            url,
            exc.__class__.__name__,
        )
        return None
    if not text or not text.strip():
        return None
    return text
