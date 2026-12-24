"""Public HTML catalogs of Telegram communities (TGStat, Telemetr, Tlgrm)."""

from __future__ import annotations

from urllib.parse import quote_plus

import httpx

from app.core.logging import get_logger
from app.engines.contracts import DiscoveredCandidate
from app.engines.discovery.base import DiscoverySource, fetch_text
from app.engines.discovery.parsing import parse_html_page

logger = get_logger(__name__)


class CatalogHtmlSource(DiscoverySource):
    """Base source for public HTML catalog search pages.

    Catalog pages are parsed for ``t.me/<username>`` links and, when present,
    explicit ``@username`` links on the catalog's own domain. Unavailable,
    anti-bot protected or unknown-layout pages yield an empty list so other
    sources can still contribute.
    """

    name = "catalog"
    search_url_template = ""

    def build_url(self, query: str) -> str:
        """Build the catalog search URL with an urlencoded query."""
        return self.search_url_template.format(query=quote_plus(query))

    async def search(
        self,
        query: str,
        client: httpx.AsyncClient,
        limit: int,
    ) -> list[DiscoveredCandidate]:
        cleaned_query = (query or "").strip()
        if limit <= 0 or not cleaned_query or not self.search_url_template:
            return []
        url = self.build_url(cleaned_query)
        html = await fetch_text(client, url, source_name=self.name)
        if html is None:
            return []
        try:
            return parse_html_page(
                html,
                page_url=url,
                origin=self.name,
                query=cleaned_query,
                limit=limit,
                allow_catalog_handles=True,
            )
        except Exception as exc:
            logger.warning(
                "Discovery source %s: failed to parse %s (%s)",
                self.name,
                url,
                exc.__class__.__name__,
            )
            return []


class TGStatCatalogSource(CatalogHtmlSource):
    """Public TGStat search page for channels and chats."""

    name = "catalog_tgstat"
    search_url_template = "https://tgstat.ru/search?q={query}"


class TelemetrCatalogSource(CatalogHtmlSource):
    """Public Telemetr catalog search page."""

    name = "catalog_telemetr"
    search_url_template = "https://telemetr.me/search?q={query}"


class TlgrmCatalogSource(CatalogHtmlSource):
    """Public Tlgrm channel catalog search page."""

    name = "catalog_tlgrm"
    search_url_template = "https://tlgrm.ru/search?query={query}"
