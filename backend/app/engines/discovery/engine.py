"""DiscoveryEngine: query several legal public sources, deduplicate and limit results."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import replace

import httpx

from app.core.config import get_settings
from app.core.logging import get_logger
from app.engines.contracts import DiscoveredCandidate
from app.engines.discovery.base import DEFAULT_HEADERS, DiscoverySource
from app.engines.discovery.catalogs import TelemetrCatalogSource, TGStatCatalogSource, TlgrmCatalogSource
from app.engines.discovery.configured import ConfiguredUrlSource
from app.engines.discovery.parsing import merge_candidates, sanitize_candidate
from app.engines.discovery.search_engines import BingSource, DuckDuckGoSource, YandexSource

logger = get_logger(__name__)


def default_sources() -> list[DiscoverySource]:
    """Return the built-in source set in deterministic priority order.

    User-configured feeds run first because they are explicit and predictable;
    public catalogs follow, then public search engine HTML pages. The first
    source that yields a username wins its fields, later duplicates only fill
    missing values.
    """
    return [
        ConfiguredUrlSource(),
        TGStatCatalogSource(),
        TelemetrCatalogSource(),
        TlgrmCatalogSource(),
        DuckDuckGoSource(),
        BingSource(),
        YandexSource(),
    ]


class DiscoveryEngine:
    """Search public Telegram community sources and return normalized candidates."""

    def __init__(self, sources: Sequence[DiscoverySource] | None = None) -> None:
        self._sources = list(sources) if sources is not None else None

    @property
    def sources(self) -> list[DiscoverySource]:
        """Sources used by this engine instance."""
        if self._sources is None:
            return default_sources()
        return list(self._sources)

    async def search(
        self,
        query: str,
        limit: int = 100,
        client: httpx.AsyncClient | None = None,
    ) -> list[DiscoveredCandidate]:
        """Search enabled sources for ``query`` and return at most ``limit`` unique candidates."""
        settings = get_settings()
        if not settings.discovery_enabled:
            return []
        cleaned_query = query.strip() if isinstance(query, str) else ""
        if not cleaned_query:
            return []
        if limit is None:
            return []
        try:
            effective_limit = int(limit)
        except (TypeError, ValueError):
            return []
        if effective_limit <= 0:
            return []
        sources = self.sources
        if not sources:
            return []
        own_client = client is None
        if own_client:
            client = httpx.AsyncClient(
                timeout=settings.discovery_request_timeout_seconds,
                headers=dict(DEFAULT_HEADERS),
                follow_redirects=True,
            )
        assert client is not None
        try:
            batches = await asyncio.gather(
                *(
                    self._search_source(source, cleaned_query, client, effective_limit)
                    for source in sources
                )
            )
        finally:
            if own_client:
                await client.aclose()
        merged = self._merge_batches(batches, effective_limit)
        from app.engines.discovery.normalization import infer_topic

        return [
            c
            if c.inferred_topic
            else replace(c, inferred_topic=infer_topic(cleaned_query, c.title, c.description))
            for c in merged
        ]

    @staticmethod
    async def _search_source(
        source: DiscoverySource,
        query: str,
        client: httpx.AsyncClient,
        limit: int,
    ) -> list[DiscoveredCandidate]:
        source_name = str(getattr(source, "name", source.__class__.__name__))
        try:
            raw = await source.search(query, client, limit)
        except Exception as exc:
            logger.warning("Discovery source %s failed: %s", source_name, exc.__class__.__name__)
            return []
        if not raw:
            return []
        cleaned: list[DiscoveredCandidate] = []
        for item in raw:
            if not isinstance(item, DiscoveredCandidate):
                continue
            candidate = sanitize_candidate(item, query=query, default_origin=source_name)
            if candidate is not None:
                cleaned.append(candidate)
        return cleaned[:limit]

    @staticmethod
    def _merge_batches(
        batches: Sequence[list[DiscoveredCandidate]],
        limit: int,
    ) -> list[DiscoveredCandidate]:
        merged: list[DiscoveredCandidate] = []
        positions: dict[str, int] = {}
        for batch in batches:
            for candidate in batch:
                username = candidate.username
                existing = positions.get(username)
                if existing is not None:
                    merged[existing] = merge_candidates(merged[existing], candidate)
                    continue
                if len(merged) >= limit:
                    continue
                positions[username] = len(merged)
                merged.append(candidate)
        return merged[:limit]
