"""Helpers for updating collector telemetry, heartbeat and auth flags."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import as_utc, utcnow
from app.db.models import CollectorState, Source
from app.services.state import ensure_collector_state


async def count_active_sources(session: AsyncSession) -> int:
    """Count non-deleted active Telegram sources."""
    value = (
        await session.execute(
            select(func.count(Source.id)).where(
                Source.status == "active",
                Source.deleted_at.is_(None),
            )
        )
    ).scalar_one()
    return int(value or 0)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return as_utc(value).isoformat()


def state_snapshot(state: CollectorState) -> dict[str, Any]:
    """Serialize the control row for status events without sensitive fields."""
    return {
        "status": state.status,
        "instance_id": state.instance_id,
        "worker_mode": state.worker_mode,
        "telegram_user_id": state.telegram_user_id,
        "telegram_username": state.telegram_username,
        "telegram_phone_masked": state.telegram_phone_masked,
        "started_at": _iso(state.started_at),
        "last_heartbeat_at": _iso(state.last_heartbeat_at),
        "last_message_at": _iso(state.last_message_at),
        "last_import_at": _iso(state.last_import_at),
        "last_error_at": _iso(state.last_error_at),
        "last_error": state.last_error,
        "messages_processed": state.messages_processed,
        "jobs_found": state.jobs_found,
        "messages_today": state.messages_today,
        "today_date": state.today_date,
        "active_sources": state.active_sources,
        "queue_size": state.queue_size,
        "stop_requested_at": _iso(state.stop_requested_at),
        "flood_wait_until": _iso(state.flood_wait_until),
        "auth_state": state.auth_state,
        "auth_phone": state.auth_phone,
        "auth_error": state.auth_error,
        "last_reconnect_at": _iso(state.last_reconnect_at),
    }


async def mark_starting(
    session: AsyncSession,
    instance_id: str,
    worker_mode: str,
) -> CollectorState:
    """Mark a collector run as starting and bind it to an instance id."""
    state = await ensure_collector_state(session)
    now = utcnow()
    state.status = "starting"
    state.instance_id = instance_id
    state.worker_mode = worker_mode
    state.started_at = now
    state.last_heartbeat_at = now
    state.last_error = None
    state.last_error_at = None
    state.flood_wait_until = None
    state.last_reconnect_at = None
    return state


async def mark_running(session: AsyncSession) -> CollectorState:
    """Mark the collector as connected and processing updates."""
    state = await ensure_collector_state(session)
    state.status = "running"
    state.last_heartbeat_at = utcnow()
    return state


async def mark_reconnecting(
    session: AsyncSession,
    error: str,
    *,
    flood_wait_until: datetime | None = None,
) -> CollectorState:
    """Record a reconnect or FloodWait pause with a safe error message."""
    state = await ensure_collector_state(session)
    now = utcnow()
    state.status = "reconnecting"
    state.last_error = error
    state.last_error_at = now
    state.last_reconnect_at = now
    state.last_heartbeat_at = now
    if flood_wait_until is not None:
        state.flood_wait_until = flood_wait_until
    return state


async def mark_error(session: AsyncSession, error: str) -> CollectorState:
    """Mark a fatal collector error (for example a busy session lock)."""
    state = await ensure_collector_state(session)
    now = utcnow()
    state.status = "error"
    state.last_error = error
    state.last_error_at = now
    state.last_heartbeat_at = now
    return state


async def mark_stopped(session: AsyncSession, *, error: str | None = None) -> CollectorState:
    """Mark a graceful stop."""
    state = await ensure_collector_state(session)
    state.status = "stopped"
    state.last_heartbeat_at = utcnow()
    state.queue_size = 0
    if error:
        state.last_error = error
        state.last_error_at = utcnow()
    return state


async def mark_auth_required(
    session: AsyncSession,
    error: str,
    *,
    phone_masked: str | None = None,
) -> CollectorState:
    """Mark that no usable Telegram session is configured."""
    state = await ensure_collector_state(session)
    now = utcnow()
    state.status = "auth_required"
    state.auth_state = "unauthorized"
    state.auth_error = error
    state.last_error = error
    state.last_error_at = now
    state.last_heartbeat_at = now
    if phone_masked:
        state.auth_phone = phone_masked
        state.telegram_phone_masked = phone_masked
    return state


async def record_message_processed(
    session: AsyncSession,
    *,
    job_created: bool,
    published_at: datetime | None,
    active_sources: int | None = None,
) -> CollectorState:
    """Increment message/job counters and roll the UTC daily counter."""
    state = await ensure_collector_state(session)
    now = utcnow()
    today = now.date().isoformat()
    if state.today_date != today:
        state.today_date = today
        state.messages_today = 0
    state.messages_today += 1
    state.messages_processed += 1
    if job_created:
        state.jobs_found += 1
    if published_at is not None:
        published = as_utc(published_at)
        if state.last_message_at is None or published > as_utc(state.last_message_at):
            state.last_message_at = published
    if active_sources is not None:
        state.active_sources = active_sources
    state.queue_size = 0
    state.last_heartbeat_at = now
    return state


async def record_import(
    session: AsyncSession,
    *,
    imported_at: datetime | None = None,
    active_sources: int | None = None,
) -> CollectorState:
    """Update last_import_at and active source counter after history/catch-up."""
    state = await ensure_collector_state(session)
    now = imported_at or utcnow()
    state.last_import_at = now
    state.last_heartbeat_at = utcnow()
    state.active_sources = (
        active_sources if active_sources is not None else await count_active_sources(session)
    )
    state.queue_size = 0
    return state


async def update_heartbeat(
    session: AsyncSession,
    *,
    active_sources: int | None = None,
) -> CollectorState:
    """Refresh heartbeat and active source/queue gauges."""
    state = await ensure_collector_state(session)
    state.last_heartbeat_at = utcnow()
    state.active_sources = (
        active_sources if active_sources is not None else await count_active_sources(session)
    )
    state.queue_size = 0
    return state


def is_stop_requested(state: CollectorState, started_at: datetime) -> bool:
    """Return whether a fresh stop request exists for the current run."""
    requested = state.stop_requested_at
    if requested is None:
        return False
    return as_utc(requested) >= as_utc(started_at) - timedelta(seconds=1)


__all__ = [
    "count_active_sources",
    "is_stop_requested",
    "mark_auth_required",
    "mark_error",
    "mark_reconnecting",
    "mark_running",
    "mark_starting",
    "mark_stopped",
    "record_import",
    "record_message_processed",
    "state_snapshot",
    "update_heartbeat",
]
