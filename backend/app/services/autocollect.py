"""Keep one collector active after login, respecting explicit pauses."""

import asyncio

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.time import utcnow
from app.db.models import CollectorState, TelegramCredential
from app.db.session import get_session_factory
from app.services import runtime

logger = get_logger(__name__)


async def should_start(factory) -> bool:
    async with factory() as session:
        credential = await session.get(TelegramCredential, 1)
        if not credential or not credential.is_authorized:
            return False
        state = await session.get(CollectorState, 1)
        if not state:
            return True
        if state.stop_requested_at or state.status == "auth_required":
            return False
        if state.instance_id and state.status in ("starting", "running", "reconnecting"):
            return not state.last_heartbeat_at or (utcnow() - state.last_heartbeat_at).total_seconds() > 90
        return True


async def supervise_collector() -> None:
    from app.worker.worker import run_collector

    factory = get_session_factory()
    while True:
        try:
            if await should_start(factory):
                if get_settings().redis_enabled:
                    await runtime.enqueue_job("run_collector")
                else:
                    await run_collector({"session_factory": factory})
        except Exception as exc:
            logger.warning("Collector startup failed: %s", type(exc).__name__)
        await asyncio.sleep(3)
