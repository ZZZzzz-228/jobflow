"""Discovery queries, candidates review and public community search endpoints."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import discovery_rate_limit, get_current_user, require_admin
from app.core.time import utcnow
from app.db.models import SearchQuery, Source, SourceCandidate
from app.db.session import get_session
from app.schemas.common import MessageOut
from app.schemas.sources import is_valid_username
from app.schemas.sources_extra import (
    CandidateVerifyOut,
    DiscoveryCandidateListOut,
    DiscoveryCandidateOut,
    DiscoverySearchIn,
    DiscoverySearchOut,
    SearchQueryCreateIn,
    SearchQueryOut,
    SearchQueryUpdateIn,
)
from app.services import runtime

router = APIRouter(prefix="/discovery", tags=["discovery"], dependencies=[Depends(require_admin)])


async def _get_query(session: AsyncSession, query_id: int, user_id: int) -> SearchQuery:
    row = (
        await session.execute(select(SearchQuery).where(SearchQuery.id == query_id, SearchQuery.user_id == user_id))
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Поисковый запрос не найден")
    return row


async def _get_candidate(session: AsyncSession, candidate_id: int, user_id: int) -> SourceCandidate:
    row = (
        await session.execute(
            select(SourceCandidate).where(
                SourceCandidate.id == candidate_id, SourceCandidate.user_id == user_id
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Кандидат не найден")
    return row


@router.get("", response_model=DiscoveryCandidateListOut)
async def list_candidates(
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    status_filter: str | None = Query(None, alias="status", max_length=20),
    query_id: int | None = Query(None),
    q: str | None = Query(None, max_length=120),
) -> DiscoveryCandidateListOut:
    conditions = [SourceCandidate.user_id == user.id]
    if status_filter:
        conditions.append(SourceCandidate.status == status_filter)
    if query_id is not None:
        conditions.append(SourceCandidate.search_query_id == query_id)
    if q:
        pattern = f"%{q.strip().lower().lstrip('@')}%"
        conditions.append(
            or_(
                func.lower(SourceCandidate.username).like(pattern),
                func.lower(func.coalesce(SourceCandidate.title, "")).like(pattern),
                func.lower(func.coalesce(SourceCandidate.description, "")).like(pattern),
                func.lower(func.coalesce(SourceCandidate.inferred_topic, "")).like(pattern),
            )
        )
    total = (await session.execute(select(func.count(SourceCandidate.id)).where(*conditions))).scalar_one()
    rows = (
        await session.execute(
            select(SourceCandidate)
            .where(*conditions)
            .order_by(SourceCandidate.discovered_at.desc().nullslast(), SourceCandidate.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    pages = max(1, (total + page_size - 1) // page_size)
    return DiscoveryCandidateListOut(
        items=[DiscoveryCandidateOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
    )


@router.get("/queries", response_model=list[SearchQueryOut])
async def list_queries(
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[SearchQueryOut]:
    rows = (
        await session.execute(
            select(SearchQuery)
            .where(SearchQuery.user_id == user.id)
            .order_by(SearchQuery.created_at.desc(), SearchQuery.id.desc())
        )
    ).scalars().all()
    return [SearchQueryOut.model_validate(row) for row in rows]


@router.post("/queries", response_model=SearchQueryOut, status_code=status.HTTP_201_CREATED)
async def create_query(
    payload: SearchQueryCreateIn,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> SearchQueryOut:
    cleaned = payload.clean_query()
    if not cleaned:
        raise HTTPException(status_code=422, detail="Поисковый запрос не может быть пустым")
    row = SearchQuery(user_id=user.id, query=cleaned, is_active=payload.is_active)
    session.add(row)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Такой поисковый запрос уже существует") from exc
    await session.refresh(row)
    return SearchQueryOut.model_validate(row)


@router.patch("/queries/{query_id}", response_model=SearchQueryOut)
async def update_query(
    query_id: int,
    payload: SearchQueryUpdateIn,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> SearchQueryOut:
    row = await _get_query(session, query_id, user.id)
    changes = payload.model_dump(exclude_unset=True)
    if "query" in changes and changes["query"] is not None:
        cleaned = " ".join(changes["query"].split())
        if not cleaned:
            raise HTTPException(status_code=422, detail="Поисковый запрос не может быть пустым")
        row.query = cleaned
    if "is_active" in changes and changes["is_active"] is not None:
        row.is_active = changes["is_active"]
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Такой поисковый запрос уже существует") from exc
    await session.refresh(row)
    return SearchQueryOut.model_validate(row)


@router.delete("/queries/{query_id}", response_model=MessageOut)
async def delete_query(
    query_id: int,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MessageOut:
    row = await _get_query(session, query_id, user.id)
    await session.delete(row)
    await session.commit()
    return MessageOut(detail="Поисковый запрос удалён")


async def _execute_search(
    session: AsyncSession,
    user_id: int,
    query_text: str,
    limit: int | None,
    search_query_row: SearchQuery | None,
) -> DiscoverySearchOut:
    searcher: Callable[..., Awaitable[list]] = runtime.run_discovery_search
    try:
        discovered = await searcher(query_text, limit=limit)
    except Exception as exc:  # engines are expected to degrade gracefully; keep API resilient
        discovered = []
        error_text = f"Поиск временно недоступен: {type(exc).__name__}"
    else:
        error_text = None
    now = utcnow()
    discovered_count = 0
    updated_count = 0
    candidate_ids: list[int] = []
    for item in discovered:
        username = str(getattr(item, "username", "") or "").strip().lower().lstrip("@")
        if not is_valid_username(username):
            continue
        existing = (
            await session.execute(
                select(SourceCandidate).where(
                    SourceCandidate.user_id == user_id, SourceCandidate.username == username
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            candidate = SourceCandidate(
                user_id=user_id,
                search_query_id=search_query_row.id if search_query_row else None,
                username=username,
                title=getattr(item, "title", None),
                link=getattr(item, "link", None) or f"https://t.me/{username}",
                community_type=getattr(item, "community_type", "unknown") or "unknown",
                description=getattr(item, "description", None),
                inferred_topic=getattr(item, "inferred_topic", None),
                matched_query=query_text,
                origin=getattr(item, "origin", "catalog") or "catalog",
                origin_url=getattr(item, "origin_url", None),
                participants_count=getattr(item, "participants_count", None),
                telegram_chat_id=getattr(item, "telegram_chat_id", None),
                status="new",
                discovered_at=now,
                extra=getattr(item, "extra", None) or None,
            )
            session.add(candidate)
            await session.flush()
            discovered_count += 1
            candidate_ids.append(candidate.id)
            continue
        updated_count += 1
        candidate_ids.append(existing.id)
        # Refresh metadata for candidates that were not yet acted upon; never reset review status.
        changed = False
        if existing.status in ("new", "verified", "unreachable"):
            for attr, value in (
                ("title", getattr(item, "title", None)),
                ("link", getattr(item, "link", None) or f"https://t.me/{username}"),
                ("community_type", getattr(item, "community_type", "unknown")),
                ("description", getattr(item, "description", None)),
                ("inferred_topic", getattr(item, "inferred_topic", None)),
                ("matched_query", query_text),
                ("origin", getattr(item, "origin", None)),
                ("origin_url", getattr(item, "origin_url", None)),
                ("participants_count", getattr(item, "participants_count", None)),
            ):
                if value is not None and getattr(existing, attr) != value:
                    setattr(existing, attr, value)
                    changed = True
            if changed and existing.discovered_at is None:
                existing.discovered_at = now
    if search_query_row is not None:
        search_query_row.last_run_at = now
        search_query_row.last_status = "error" if error_text else ("success" if discovered_count or updated_count else "empty")
        search_query_row.last_error = error_text
        search_query_row.results_count = len(discovered)
    await session.commit()
    rows: list[SourceCandidate] = []
    if candidate_ids:
        rows = list(
            (
                await session.execute(
                    select(SourceCandidate)
                    .where(SourceCandidate.id.in_(candidate_ids))
                    .order_by(SourceCandidate.id.asc())
                )
            ).scalars().all()
        )
    return DiscoverySearchOut(
        query=query_text,
        query_id=search_query_row.id if search_query_row else None,
        discovered=discovered_count,
        updated=updated_count,
        candidates=[DiscoveryCandidateOut.model_validate(row) for row in rows],
        status="error" if error_text else "success",
        error=error_text,
    )


@router.post("/search", response_model=DiscoverySearchOut)
async def run_search(
    payload: DiscoverySearchIn,
    _: None = Depends(discovery_rate_limit),
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> DiscoverySearchOut:
    search_query_row: SearchQuery | None = None
    query_text = ""
    if payload.query_id is not None:
        search_query_row = await _get_query(session, payload.query_id, user.id)
        query_text = search_query_row.query
    elif payload.query:
        query_text = " ".join(payload.query.split())
    else:
        raise HTTPException(status_code=422, detail="Укажите query или query_id")
    return await _execute_search(session, user.id, query_text, payload.limit, search_query_row)


@router.post("/queries/{query_id}/run", response_model=DiscoverySearchOut)
async def run_query(
    query_id: int,
    _: None = Depends(discovery_rate_limit),
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    limit: int | None = Query(None, ge=1, le=500),
) -> DiscoverySearchOut:
    search_query_row = await _get_query(session, query_id, user.id)
    return await _execute_search(session, user.id, search_query_row.query, limit, search_query_row)


@router.post("/candidates/{candidate_id}/approve", response_model=DiscoveryCandidateOut)
async def approve_candidate(
    candidate_id: int,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> DiscoveryCandidateOut:
    candidate = await _get_candidate(session, candidate_id, user.id)
    if candidate.status == "added":
        raise HTTPException(status_code=409, detail="Кандидат уже добавлен в источники")
    if candidate.status == "rejected":
        raise HTTPException(status_code=409, detail="Кандидат отклонён")
    existing_source = (
        await session.execute(select(Source).where(Source.user_id == user.id, Source.username == candidate.username))
    ).scalar_one_or_none()
    if existing_source is not None and existing_source.deleted_at is None:
        candidate.status = "added"
        await session.commit()
        raise HTTPException(status_code=409, detail=f"Источник @{candidate.username} уже добавлен")
    if existing_source is not None and existing_source.deleted_at is not None:
        existing_source.deleted_at = None
        existing_source.status = "active"
        existing_source.title = candidate.title or existing_source.title
        existing_source.description = candidate.description or existing_source.description
        existing_source.source_type = candidate.community_type or existing_source.source_type
        existing_source.telegram_chat_id = candidate.telegram_chat_id or existing_source.telegram_chat_id
        existing_source.last_error = None
        source = existing_source
    else:
        source = Source(
            user_id=user.id,
            username=candidate.username,
            title=candidate.title,
            source_type=candidate.community_type or "unknown",
            link=candidate.link or f"https://t.me/{candidate.username}",
            description=candidate.description,
            status="active",
            telegram_chat_id=candidate.telegram_chat_id,
            initial_import_days=7,
        )
        session.add(source)
    candidate.status = "added"
    candidate.validation_error = None
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail=f"Источник @{candidate.username} уже добавлен") from exc
    await session.refresh(candidate)
    return DiscoveryCandidateOut.model_validate(candidate)


@router.post("/candidates/{candidate_id}/reject", response_model=DiscoveryCandidateOut)
async def reject_candidate(
    candidate_id: int,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> DiscoveryCandidateOut:
    candidate = await _get_candidate(session, candidate_id, user.id)
    if candidate.status == "added":
        raise HTTPException(status_code=409, detail="Кандидат уже добавлен в источники")
    candidate.status = "rejected"
    await session.commit()
    await session.refresh(candidate)
    return DiscoveryCandidateOut.model_validate(candidate)


@router.post("/candidates/{candidate_id}/verify", response_model=CandidateVerifyOut)
async def verify_candidate(
    candidate_id: int,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> CandidateVerifyOut:
    candidate = await _get_candidate(session, candidate_id, user.id)
    if candidate.status == "added":
        return CandidateVerifyOut(
            id=candidate.id, username=candidate.username, status=candidate.status,
            available=True, detail="Источник уже добавлен",
        )
    available: bool | None = None
    detail_text: str | None = None
    try:
        from app.engines.discovery.validator import CommunityValidator

        validator = CommunityValidator()
        result = await validator.check(candidate.username)
        available = bool(getattr(result, "valid", False))
        detail_text = getattr(result, "error", None) or ("Сообщество доступно" if available else "Сообщество не найдено или закрыто")
        if available:
            candidate.title = getattr(result, "title", None) or candidate.title
            candidate.description = getattr(result, "description", None) or candidate.description
            candidate.telegram_chat_id = getattr(result, "chat_id", None) or candidate.telegram_chat_id
            candidate.community_type = getattr(result, "community_type", None) or candidate.community_type
            candidate.participants_count = getattr(result, "participants_count", None) or candidate.participants_count
            candidate.status = "verified"
        else:
            candidate.status = "unreachable"
        candidate.validation_error = None if available else detail_text
    except Exception as exc:
        available = None
        detail_text = "Проверка недоступна: модуль валидации сообществ не готов"
        candidate.validation_error = f"{type(exc).__name__}"
    candidate.last_checked_at = utcnow()
    await session.commit()
    await session.refresh(candidate)
    return CandidateVerifyOut(
        id=candidate.id,
        username=candidate.username,
        status=candidate.status,
        available=available,
        detail=detail_text,
        title=candidate.title,
        participants_count=candidate.participants_count,
        community_type=candidate.community_type,
    )

