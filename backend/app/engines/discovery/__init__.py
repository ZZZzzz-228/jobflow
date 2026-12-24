"""Public community discovery engine and community availability validator."""

from app.engines.discovery.base import DEFAULT_HEADERS, DEFAULT_USER_AGENT, DiscoverySource
from app.engines.discovery.catalogs import TelemetrCatalogSource, TGStatCatalogSource, TlgrmCatalogSource
from app.engines.discovery.configured import ConfiguredUrlSource
from app.engines.discovery.engine import DiscoveryEngine, default_sources
from app.engines.discovery.search_engines import BingSource, DuckDuckGoSource, YandexSource
from app.engines.discovery.validator import (
    Checker,
    CommunityChecker,
    CommunityValidator,
    ValidationResult,
    check_telegram_page,
    parse_telegram_page_html,
)

__all__ = [
    "DEFAULT_HEADERS",
    "DEFAULT_USER_AGENT",
    "BingSource",
    "Checker",
    "CommunityChecker",
    "CommunityValidator",
    "ConfiguredUrlSource",
    "DiscoveryEngine",
    "DiscoverySource",
    "DuckDuckGoSource",
    "TGStatCatalogSource",
    "TelemetrCatalogSource",
    "TlgrmCatalogSource",
    "ValidationResult",
    "YandexSource",
    "check_telegram_page",
    "default_sources",
    "parse_telegram_page_html",
]
