"""Integration seam between the API layer and optional runtime engines.

API code imports these wrappers instead of engine modules directly, so the API
stays testable when Telegram or discovery modules are monkeypatched. Each
function lazily imports its implementation from app.engines.*.
"""

from __future__ import annotations

from typing import Any

from app.core.config import get_settings
from app.engines.contracts import AuthStep, DiscoveredCandidate
from app.services.ws_manager import publish_event


def get_auth_service() -> Any:
    """Return an object implementing start/submit_code/submit_password/logout/status."""
    from app.engines.telegram.auth_service import TelegramAuthService  # lazy import

    return TelegramAuthService()


def get_message_processor() -> Any:
    """Return an object implementing async process(session, message) -> ProcessOutcome."""
    from app.engines.parser.pipeline import MessageProcessor  # lazy import

    return MessageProcessor()


def get_discovery_engine() -> Any:
    """Return an object implementing async search(query, limit=..., client=None)."""
    from app.engines.discovery.engine import DiscoveryEngine  # lazy import

    return DiscoveryEngine()


async def match_keywords_for_user(
    session: Any,
    user_id: int,
    text: str,
    *,
    group_id: int | None = None,
) -> Any:
    """Evaluate a text against the user's active keyword rules (or defaults)."""
    from app.engines.keywords.matcher import load_rules_for_user, match_keywords  # lazy import

    rules = await load_rules_for_user(session, user_id, group_id=group_id)
    return match_keywords(text, rules)


async def run_discovery_search(query: str, *, limit: int | None = None) -> list[DiscoveredCandidate]:
    settings = get_settings()
    engine = get_discovery_engine()
    return await engine.search(query, limit=limit or settings.discovery_max_candidates_per_query)


async def enqueue_job(function_name: str, *args: Any, **kwargs: Any) -> bool:
    """Best-effort ARQ enqueue. Returns False when Redis/ARQ is not configured."""
    settings = get_settings()
    if not settings.redis_enabled:
        return False
    try:
        from arq import create_pool
        from arq.connections import RedisSettings

        pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
        try:
            if function_name == "run_collector":
                kwargs["_job_id"] = "jobflow:collector"
            await pool.enqueue_job(function_name, *args, _queue_name=settings.redis_queue_name, **kwargs)
        finally:
            await pool.aclose()
        return True
    except Exception:
        return False

__all__ = [
    "AuthStep",
    "DiscoveredCandidate",
    "enqueue_job",
    "get_auth_service",
    "get_discovery_engine",
    "get_message_processor",
    "run_discovery_search",
    "match_keywords_for_user",
    "publish_event",
]

