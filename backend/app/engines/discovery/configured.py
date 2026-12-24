"""User-configured discovery catalog URL templates (HTML pages or JSON feeds)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Sequence
from typing import Any
from urllib.parse import quote_plus, urlsplit

import httpx

from app.core.config import get_settings
from app.core.logging import get_logger
from app.engines.contracts import DiscoveredCandidate
from app.engines.discovery.base import DiscoverySource, fetch_response
from app.engines.discovery.parsing import dedupe_candidates, parse_html_page, parse_json_feed

logger = get_logger(__name__)


class ConfiguredUrlSource(DiscoverySource):
    """Search user-defined URL templates from ``Settings.discovery_catalog_urls``.

    Each template must contain the ``{query}`` placeholder; it is replaced with
    the URL-encoded query. Both HTML pages containing ``t.me/<username>`` links
    and JSON feeds (a list or ``{"items": [...]}``) are supported. Failures of
    one template are isolated from the remaining templates.
    """

    name = "configured_url"

    def __init__(self, urls: Sequence[str] | None = None) -> None:
        self._urls = list(urls) if urls is not None else None

    def templates(self) -> list[str]:
        """Return configured templates (explicit ones or Settings values)."""
        if self._urls is not None:
            return list(self._urls)
        return list(get_settings().catalog_urls)

    def build_url(self, query: str, template: str | None = None) -> str:
        """Substitute the URL-encoded query into a catalog URL template."""
        from urllib.parse import quote

        chosen = template or (self.templates() or [""])[0]
        return chosen.replace("{query}", quote(query, safe=""))

    async def search(
        self,
        query: str,
        client: httpx.AsyncClient,
        limit: int,
    ) -> list[DiscoveredCandidate]:
        cleaned_query = (query or "").strip()
        if limit <= 0 or not cleaned_query:
            return []
        templates = [
            template.strip()
            for template in self.templates()
            if isinstance(template, str) and template.strip()
        ]
        valid_templates = [template for template in templates if "{query}" in template]
        if not valid_templates:
            return []
        batches = await asyncio.gather(
            *(
                self._search_template(template, cleaned_query, client, limit)
                for template in valid_templates
            ),
            return_exceptions=True,
        )
        merged: list[DiscoveredCandidate] = []
        for batch in batches:
            if isinstance(batch, BaseException):
                logger.warning(
                    "Discovery source %s: template failed (%s)",
                    self.name,
                    batch.__class__.__name__,
                )
                continue
            merged.extend(batch)
        return dedupe_candidates(merged, limit)

    async def _search_template(
        self,
        template: str,
        query: str,
        client: httpx.AsyncClient,
        limit: int,
    ) -> list[DiscoveredCandidate]:
        url = template.replace("{query}", quote_plus(query))
        try:
            parsed = urlsplit(url)
        except ValueError:
            return []
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            logger.info("Discovery source %s: skipping unsupported URL template %r", self.name, template)
            return []
        response = await fetch_response(client, url, source_name=self.name)
        if response is None:
            return []
        content_type = (response.headers.get("content-type") or "").lower()
        if "json" in content_type:
            try:
                data: Any = response.json()
            except Exception as exc:
                logger.warning(
                    "Discovery source %s: invalid JSON from %s (%s)",
                    self.name,
                    url,
                    exc.__class__.__name__,
                )
                text = self._safe_text(response)
                if text and text.lstrip().startswith("<"):
                    return self._parse_html(text, url, query, limit)
                return []
            return parse_json_feed(data, origin=self.name, origin_url=url, query=query, limit=limit)
        text = self._safe_text(response)
        if text is None:
            return []
        if text.lstrip().startswith(("[", "{")):
            try:
                data = json.loads(text)
            except ValueError:
                data = None
            if data is not None:
                return parse_json_feed(data, origin=self.name, origin_url=url, query=query, limit=limit)
        return self._parse_html(text, url, query, limit)

    @staticmethod
    def _safe_text(response: httpx.Response) -> str | None:
        try:
            text = response.text
        except Exception:
            return None
        return text if text and text.strip() else None

    def _parse_html(
        self,
        html_text: str,
        url: str,
        query: str,
        limit: int,
    ) -> list[DiscoveredCandidate]:
        try:
            return parse_html_page(
                html_text,
                page_url=url,
                origin=self.name,
                query=query,
                limit=limit,
                allow_catalog_handles=False,
            )
        except Exception as exc:
            logger.warning(
                "Discovery source %s: failed to parse HTML from %s (%s)",
                self.name,
                url,
                exc.__class__.__name__,
            )
            return []
