"""Telegram source management endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_admin, resolve_data_owner_id
from app.core.time import utcnow
from app.db.models import Job, Source, TelegramMessage
from app.db.session import get_session
from app.schemas.sources import (
    SourceCheckOut,
    SourceCreateIn,
    SourceListOut,
    SourceMessageOut,
    SourceOut,
    SourceStatsOut,
    SourceUpdateIn,
    is_valid_username,
    normalize_username,
)

router = APIRouter(prefix="/sources", tags=["sources"])

RESERVED_USERNAMES = {
    "joinchat", "share", "proxy", "addstickers", "addemoji", "boost", "telegram", "durov",
    "socks", "setlanguage", "confirmphone", "login", "invoice", "addlist", "iv",
}


async def _get_owned_source(session: AsyncSession, source_id: int, user_id: int) -> Source:
    result = await session.execute(
        select(Source).where(
            Source.id == source_id,
            Source.user_id == user_id,
            Source.deleted_at.is_(None),
        )
    )
    source = result.scalar_one_or_none()
    if source is None:
        raise HTTPException(status_code=404, detail="Источник не найден")
    return source


@router.get("", response_model=SourceListOut)
async def list_sources(
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    status_filter: str | None = Query(None, alias="status", max_length=20),
    q: str | None = Query(None, max_length=120),
) -> SourceListOut:
    owner_id = await resolve_data_owner_id(session, user)
    conditions = [Source.user_id == owner_id, Source.deleted_at.is_(None)]
    if status_filter:
        conditions.append(Source.status == status_filter)
    if q:
        pattern = f"%{q.strip().lower().lstrip('@')}%"
        conditions.append(
            func.lower(Source.username).like(pattern)
            | func.lower(func.coalesce(Source.title, "")).like(pattern)
        )
    rows = (
        await session.execute(select(Source).where(*conditions).order_by(Source.created_at.desc(), Source.id.desc()))
    ).scalars().all()
    return SourceListOut(items=[SourceOut.model_validate(row) for row in rows], total=len(rows))


@router.post("", response_model=SourceOut, status_code=status.HTTP_201_CREATED)
async def create_source(
    payload: SourceCreateIn,
    user=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> SourceOut:
    username = normalize_username(payload.username, payload.link)
    if not username:
        raise HTTPException(status_code=422, detail="Укажите username или ссылку на Telegram-сообщество")
    if not is_valid_username(username) or username in RESERVED_USERNAMES or username.isdigit():
        raise HTTPException(
            status_code=422,
            detail="Некорректный username Telegram. Допустимы латинские буквы, цифры и _ (5–32 символа)",
        )
    existing = (
        await session.execute(select(Source).where(Source.user_id == user.id, Source.username == username))
    ).scalar_one_or_none()
    if existing is not None:
        if existing.deleted_at is None:
            raise HTTPException(status_code=409, detail=f"Источник @{username} уже добавлен")
        raise HTTPException(
            status_code=409,
            detail=f"Источник @{username} был удалён ранее. Восстановите его или используйте другое имя",
        )
    source = Source(
        user_id=user.id,
        username=username,
        title=payload.title,
        link=f"https://t.me/{username}",
        source_type="unknown",
        status="pending",
        initial_import_days=payload.initial_import_days or 7,
    )
    session.add(source)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail=f"Источник @{username} уже существует") from exc
    await session.refresh(source)
    return SourceOut.model_validate(source)


@router.get("/{source_id}", response_model=SourceOut)
async def get_source(
    source_id: int,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> SourceOut:
    owner_id = await resolve_data_owner_id(session, user)
    source = await _get_owned_source(session, source_id, owner_id)
    return SourceOut.model_validate(source)


@router.patch("/{source_id}", response_model=SourceOut)
async def update_source(
    source_id: int,
    payload: SourceUpdateIn,
    user=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> SourceOut:
    source = await _get_owned_source(session, source_id, user.id)
    changes = payload.model_dump(exclude_unset=True)
    for field in ("title", "description", "initial_import_days"):
        if field in changes:
            setattr(source, field, changes[field])
    if "status" in changes and changes["status"] is not None:
        new_status = changes["status"]
        if new_status == "active":
            source.last_error = None
        source.status = new_status
    await session.commit()
    await session.refresh(source)
    return SourceOut.model_validate(source)


@router.delete("/{source_id}")
async def delete_source(
    source_id: int,
    user=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    source = await _get_owned_source(session, source_id, user.id)
    username = source.username
    source.deleted_at = utcnow()
    source.status = "deleted"
    await session.commit()
    return {"detail": f"Источник @{username} удалён", "id": source_id}


@router.post("/{source_id}/pause", response_model=SourceOut)
async def pause_source(
    source_id: int,
    user=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> SourceOut:
    source = await _get_owned_source(session, source_id, user.id)
    source.status = "paused"
    await session.commit()
    await session.refresh(source)
    return SourceOut.model_validate(source)


@router.post("/{source_id}/resume", response_model=SourceOut)
async def resume_source(
    source_id: int,
    user=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> SourceOut:
    source = await _get_owned_source(session, source_id, user.id)
    source.status = "active"
    source.last_error = None
    await session.commit()
    await session.refresh(source)
    return SourceOut.model_validate(source)


@router.post("/{source_id}/check", response_model=SourceCheckOut)
async def check_source(
    source_id: int,
    user=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> SourceCheckOut:
    source = await _get_owned_source(session, source_id, user.id)
    now = utcnow()
    source.last_checked_at = now
    await session.commit()
    return SourceCheckOut(
        id=source.id,
        status=source.status,
        available=None,
        checked_at=now,
        detail="Проверка доступности выполняется Telegram Collector (требуется авторизованный аккаунт)",
    )


@router.get("/{source_id}/messages", response_model=list[SourceMessageOut])
async def source_messages(
    source_id: int,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    limit: int = Query(20, ge=1, le=100),
) -> list[SourceMessageOut]:
    owner_id = await resolve_data_owner_id(session, user)
    source = await _get_owned_source(session, source_id, owner_id)
    rows = (
        await session.execute(
            select(TelegramMessage)
            .where(TelegramMessage.source_id == source.id)
            .order_by(TelegramMessage.published_at.desc(), TelegramMessage.id.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [SourceMessageOut.model_validate(row) for row in rows]


@router.get("/{source_id}/stats", response_model=SourceStatsOut)
async def source_stats(
    source_id: int,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> SourceStatsOut:
    owner_id = await resolve_data_owner_id(session, user)
    source = await _get_owned_source(session, source_id, owner_id)
    total_messages = (
        await session.execute(select(func.count(TelegramMessage.id)).where(TelegramMessage.source_id == source.id))
    ).scalar_one()
    processed = (
        await session.execute(
            select(func.count(TelegramMessage.id)).where(
                TelegramMessage.source_id == source.id, TelegramMessage.is_processed.is_(True)
            )
        )
    ).scalar_one()
    matched = (
        await session.execute(
            select(func.count(TelegramMessage.id)).where(
                TelegramMessage.source_id == source.id, TelegramMessage.is_matched.is_(True)
            )
        )
    ).scalar_one()
    jobs_count = (
        await session.execute(
            select(func.count(Job.id)).where(Job.source_id == source.id, Job.deleted_at.is_(None))
        )
    ).scalar_one()
    return SourceStatsOut(
        source=SourceOut.model_validate(source),
        messages_processed=processed,
        messages_unprocessed=max(0, total_messages - processed),
        messages_matched=matched,
        jobs_count=jobs_count,
        last_message_at=source.last_message_at,
        last_import_at=source.last_import_at,
        last_error=source.last_error,
        status=source.status,
    )

