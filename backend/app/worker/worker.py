"""ARQ worker entry point for the Telegram collector and scheduled helpers."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from arq.connections import RedisSettings

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.core.time import utcnow
from app.db.models import CollectorState
from app.db.session import get_session_factory, reset_engine
from app.engines.telegram import state as collector_state
from app.engines.telegram.collector import Collector
from app.engines.telegram.lock import SessionLockError

logger = get_logger(__name__)


def redis_settings_from_url(url: str) -> RedisSettings:
    """Build ARQ RedisSettings from a redis:// URL."""
    return RedisSettings.from_dsn(url)


async def startup(ctx: dict[str, Any]) -> None:
    """Configure logging and expose the DB session factory in the worker context."""
    configure_logging()
    settings = get_settings()
    settings.ensure_directories()
    await reset_engine()
    ctx["session_factory"] = get_session_factory()
    ctx["collector_task"] = None
    ctx["instance_id"] = uuid.uuid4().hex[:12]
    logger.info("ARQ worker started")


async def shutdown(ctx: dict[str, Any]) -> None:
    """Cancel a running collector and dispose the engine."""
    task: asyncio.Task[Any] | None = ctx.get("collector_task")
    ctx["collector_task"] = None
    if task is not None and not task.done():
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):
            pass
    await reset_engine()


async def run_collector(ctx: dict[str, Any]) -> dict[str, Any]:
    """Run the Telegram collector inside the ARQ worker until a stop is requested."""
    settings = get_settings()
    session_factory = ctx.get("session_factory") or get_session_factory()
    ctx["session_factory"] = session_factory
    state = {"running": False}
    collector: Collector | None = None
    try:
        async with session_factory() as session:
            control = await session.get(CollectorState, 1)
            if control and control.stop_requested_at:
                if not control.instance_id and control.status == "stopping":
                    await collector_state.mark_stopped(session)
                    await session.commit()
                return {"status": "stopped"}
        collector = await Collector.from_database(
            session_factory,
            settings=settings,
            worker_mode="docker" if settings.is_production else "local",
            instance_id=ctx.get("instance_id") or uuid.uuid4().hex[:12],
        )
        if collector is None:
            return {"status": "auth_required"}
        state["running"] = True
        ctx["collector"] = collector
        task = asyncio.current_task()
        ctx["collector_task"] = task

        async def _watchdog() -> None:
            while not collector._stop_event.is_set():
                await asyncio.sleep(1.0)
                if await collector._check_stop_requested():
                    collector.request_stop()
                    break

        watchdog = asyncio.create_task(_watchdog())
        try:
            await collector.run(acquire_lock=True)
        finally:
            watchdog.cancel()
            try:
                await watchdog
            except asyncio.CancelledError:
                pass
        return {"status": "stopped"}
    except SessionLockError as exc:
        logger.warning("Collector not started: another instance holds the session lock")
        return {"status": "error", "error": str(exc)}
    except asyncio.CancelledError:
        if collector is not None:
            collector.request_stop()
            await collector.stop()
        raise
    except Exception as exc:
        logger.exception("Collector job failed: %s", type(exc).__name__)
        try:
            async with session_factory() as session:
                await collector_state.mark_error(session, f"Ошибка Collector: {type(exc).__name__}")
                await session.commit()
        except Exception:
            pass
        return {"status": "error", "error": type(exc).__name__}
    finally:
        state["running"] = False


async def heartbeat(ctx: dict[str, Any]) -> dict[str, Any]:
    """Periodic heartbeat that refreshes CollectorState when the collector is idle."""
    session_factory = ctx.get("session_factory") or get_session_factory()
    try:
        async with session_factory() as session:
            state = await collector_state.ensure_collector_state(session)
            if state.status in ("running", "starting", "reconnecting"):
                state.last_heartbeat_at = utcnow()
            await session.commit()
            return {"status": state.status, "ts": utcnow().isoformat()}
    except Exception as exc:
        logger.warning("Heartbeat failed: %s", type(exc).__name__)
        return {"status": "error"}


def _redis_settings() -> RedisSettings:
    settings = get_settings()
    if not settings.redis_url:
        return RedisSettings(host="localhost", port=6379)
    return redis_settings_from_url(settings.redis_url)


class WorkerSettings:
    """ARQ worker configuration: `arq app.worker.worker.WorkerSettings`."""

    functions = [run_collector, heartbeat]
    cron_jobs: list[Any] = []
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = _redis_settings()
    max_jobs = 5
    job_timeout = 3600
    keep_result = 0
    queue_name = get_settings().redis_queue_name or "jobagg:arq"


__all__ = ["WorkerSettings", "heartbeat", "run_collector", "shutdown", "startup"]

