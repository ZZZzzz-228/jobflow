"""Durable parser queue shared by the collector and monitoring API."""

from sqlalchemy import case, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utcnow
from app.db.models import Source, TelegramMessage

MAX_ATTEMPTS = 5


def _unfinished(owner_id: int | None = None):
    sources = select(Source.id).where(Source.deleted_at.is_(None), Source.status == "active")
    if owner_id is not None:
        sources = sources.where(Source.user_id == owner_id)
    return TelegramMessage.source_id.in_(sources), TelegramMessage.is_processed.is_(False)


async def due_ids(session: AsyncSession, limit: int = 25) -> list[int]:
    rows = await session.scalars(
        select(TelegramMessage.id)
        .where(
            *_unfinished(),
            TelegramMessage.attempts < MAX_ATTEMPTS,
            or_(TelegramMessage.retry_at.is_(None), TelegramMessage.retry_at <= utcnow()),
        )
        .order_by(TelegramMessage.id)
        .limit(limit)
    )
    return list(rows)


async def queue_stats(session: AsyncSession, owner_id: int) -> tuple[int, int, int]:
    pending = TelegramMessage.attempts < MAX_ATTEMPTS
    total, waiting, oldest = (await session.execute(
        select(
            func.count(),
            func.count(case((pending, 1))),
            func.min(case((pending, TelegramMessage.created_at))),
        ).where(*_unfinished(owner_id))
    )).one()
    lag = max(0, int((utcnow() - oldest).total_seconds())) if oldest else 0
    return waiting, total - waiting, lag


async def requeue_failed(session: AsyncSession, owner_id: int) -> int:
    result = await session.execute(
        update(TelegramMessage)
        .where(*_unfinished(owner_id), TelegramMessage.attempts >= MAX_ATTEMPTS)
        .values(attempts=0, retry_at=None, error=None)
        .execution_options(synchronize_session=False)
    )
    await session.commit()
    return result.rowcount
