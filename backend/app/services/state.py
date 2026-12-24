"""Helpers for the single-row collector_state control/telemetry record."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import CollectorState

COLLECTOR_STATE_ID = 1


async def ensure_collector_state(session: AsyncSession) -> CollectorState:
    """Return the collector_state row, creating it if it does not exist yet."""
    state = (
        await session.execute(select(CollectorState).where(CollectorState.id == COLLECTOR_STATE_ID))
    ).scalar_one_or_none()
    if state is None:
        state = CollectorState(id=COLLECTOR_STATE_ID, status="stopped", auth_state="unauthorized")
        session.add(state)
        await session.flush()
    return state

