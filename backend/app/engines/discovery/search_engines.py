"""Public HTML search engines used as discovery sources (no API keys)."""

from __future__ import annotations

from urllib.parse import quote_plus

import httpx

from app.core.logging import get_logger
from app.engines.contracts import DiscoveredCandidate
from app.engines.discovery.base import DiscoverySource, fetch_text
from app.engines.discovery.parsing import SerpSelectors, parse_serp_html

logger = get_logger(__name__)


class SearchEngineHtmlSource(DiscoverySource):
    """Base source for public HTML search result pages."""

    name = "search"
    search_url_template = ""
    selectors = SerpSelectors(containers=(), titles=(), links=(), snippets=())

    def build_url(self, query: str) -> str:
        """Build the search URL with an urlencoded query."""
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
            return parse_serp_html(
                html,
                page_url=url,
                origin=self.name,
                query=cleaned_query,
                limit=limit,
                selectors=self.selectors,
            )
        except Exception as exc:
            logger.warning(
                "Discovery source %s: failed to parse %s (%s)",
                self.name,
                url,
                exc.__class__.__name__,
            )
            return []


class DuckDuckGoSource(SearchEngineHtmlSource):
    """DuckDuckGo HTML endpoint (html.duckduckgo.com)."""

    name = "search_duckduckgo"
    search_url_template = "https://html.duckduckgo.com/html/?q={query}"
    selectors = SerpSelectors(
        containers=("div.result", "div.web-result"),
        titles=("a.result__a", "h2 a"),
        links=("a.result__a", "h2 a"),
        snippets=(".result__snippet",),
    )


class BingSource(SearchEngineHtmlSource):
    """Bing public HTML search results (www.bing.com/search)."""

    name = "search_bing"
    search_url_template = "https://www.bing.com/search?q={query}"
    selectors = SerpSelectors(
        containers=("li.b_algo",),
        titles=("h2 a", "h2"),
        links=("h2 a",),
        snippets=(".b_caption p", ".b_snippet", "p"),
    )


class YandexSource(SearchEngineHtmlSource):
    """Yandex public HTML search results (yandex.com/search)."""

    name = "search_yandex"
    search_url_template = "https://yandex.com/search/?text={query}"
    selectors = SerpSelectors(
        containers=("li.serp-item", ".serp-item", ".organic"),
        titles=(".OrganicTitle-Link", "h2 a", "h2"),
        links=(".OrganicTitle-Link", "h2 a", "a[href]"),
        snippets=(".OrganicTextContentSpan", ".TextContainer", "p"),
    )
