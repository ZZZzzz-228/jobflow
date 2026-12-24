"""Keyword groups, rules and rule testing endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_user, require_admin
from app.db.models import Keyword, KeywordGroup
from app.db.session import get_session
from app.schemas.common import MessageOut
from app.schemas.keywords import (
    GroupMatchOut,
    KeywordCreateIn,
    KeywordGroupCreateIn,
    KeywordGroupOut,
    KeywordGroupUpdateIn,
    KeywordOut,
    KeywordTestIn,
    KeywordTestOut,
    KeywordUpdateIn,
)
from app.services import runtime

router = APIRouter(prefix="/keywords", tags=["keywords"], dependencies=[Depends(require_admin)])
groups_router = APIRouter(prefix="/keyword-groups", tags=["keywords"], dependencies=[Depends(require_admin)])


async def _load_groups(session: AsyncSession, user_id: int, group_id: int | None = None) -> list[KeywordGroup]:
    statement = (
        select(KeywordGroup)
        .where(KeywordGroup.user_id == user_id)
        .options(selectinload(KeywordGroup.keywords))
        .order_by(KeywordGroup.priority.asc(), KeywordGroup.id.asc())
    )
    if group_id is not None:
        statement = statement.where(KeywordGroup.id == group_id)
    return list((await session.execute(statement)).scalars().unique().all())


@router.get("", response_model=list[KeywordGroupOut])
async def list_keywords(
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[KeywordGroupOut]:
    groups = await _load_groups(session, user.id)
    return [KeywordGroupOut.model_validate(group) for group in groups]


@router.post("", response_model=KeywordOut, status_code=status.HTTP_201_CREATED)
async def create_keyword(
    payload: KeywordCreateIn,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> KeywordOut:
    if payload.group_id is not None:
        group = (
            await session.execute(
                select(KeywordGroup).where(KeywordGroup.id == payload.group_id, KeywordGroup.user_id == user.id)
            )
        ).scalar_one_or_none()
        if group is None:
            raise HTTPException(status_code=404, detail="Группа ключевых слов не найдена")
    keyword = Keyword(
        user_id=user.id,
        group_id=payload.group_id,
        value=payload.value,
        kind=payload.kind,
        synonyms=payload.synonyms,
        language=payload.language,
        is_active=payload.is_active,
        priority=payload.priority,
        weight=payload.weight,
    )
    session.add(keyword)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Такое правило уже есть в выбранной группе") from exc
    await session.refresh(keyword)
    return KeywordOut.model_validate(keyword)


@router.get("/{keyword_id}", response_model=KeywordOut)
async def get_keyword(
    keyword_id: int,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> KeywordOut:
    keyword = (
        await session.execute(select(Keyword).where(Keyword.id == keyword_id, Keyword.user_id == user.id))
    ).scalar_one_or_none()
    if keyword is None:
        raise HTTPException(status_code=404, detail="Ключевое слово не найдено")
    return KeywordOut.model_validate(keyword)


@router.patch("/{keyword_id}", response_model=KeywordOut)
async def update_keyword(
    keyword_id: int,
    payload: KeywordUpdateIn,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> KeywordOut:
    keyword = (
        await session.execute(select(Keyword).where(Keyword.id == keyword_id, Keyword.user_id == user.id))
    ).scalar_one_or_none()
    if keyword is None:
        raise HTTPException(status_code=404, detail="Ключевое слово не найдено")
    changes = payload.model_dump(exclude_unset=True)
    if "group_id" in changes and changes["group_id"] is not None:
        group = (
            await session.execute(
                select(KeywordGroup).where(KeywordGroup.id == changes["group_id"], KeywordGroup.user_id == user.id)
            )
        ).scalar_one_or_none()
        if group is None:
            raise HTTPException(status_code=404, detail="Группа ключевых слов не найдена")
    for field, value in changes.items():
        setattr(keyword, field, value)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Такое правило уже есть в выбранной группе") from exc
    await session.refresh(keyword)
    return KeywordOut.model_validate(keyword)


@router.delete("/{keyword_id}", response_model=MessageOut)
async def delete_keyword(
    keyword_id: int,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MessageOut:
    keyword = (
        await session.execute(select(Keyword).where(Keyword.id == keyword_id, Keyword.user_id == user.id))
    ).scalar_one_or_none()
    if keyword is None:
        raise HTTPException(status_code=404, detail="Ключевое слово не найдено")
    await session.delete(keyword)
    await session.commit()
    return MessageOut(detail="Ключевое слово удалено")


@router.post("/test", response_model=KeywordTestOut)
async def test_keywords(
    payload: KeywordTestIn,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> KeywordTestOut:
    if payload.group_id is not None:
        group = (
            await session.execute(
                select(KeywordGroup).where(KeywordGroup.id == payload.group_id, KeywordGroup.user_id == user.id)
            )
        ).scalar_one_or_none()
        if group is None:
            raise HTTPException(status_code=404, detail="Группа ключевых слов не найдена")
    result = await runtime.match_keywords_for_user(
        session, user.id, payload.text[:20_000], group_id=payload.group_id
    )
    return KeywordTestOut(
        matched=result.matched,
        excluded=result.excluded,
        matched_terms=list(result.matched_terms),
        excluded_terms=list(result.excluded_terms),
        relevance_score=float(result.relevance_score),
        groups=[
            GroupMatchOut(
                group_id=group_match.group_id,
                group_name=group_match.group_name,
                matched=group_match.matched,
                excluded=group_match.excluded,
                matched_terms=list(group_match.matched_terms),
                excluded_terms=list(group_match.excluded_terms),
                score=float(group_match.score),
            )
            for group_match in result.groups
        ],
        used_fallback_no_rules=bool(getattr(result, "used_fallback_no_rules", False)),
    )


@groups_router.get("", response_model=list[KeywordGroupOut])
async def list_groups(
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[KeywordGroupOut]:
    groups = await _load_groups(session, user.id)
    return [KeywordGroupOut.model_validate(group) for group in groups]


@groups_router.post("", response_model=KeywordGroupOut, status_code=status.HTTP_201_CREATED)
async def create_group(
    payload: KeywordGroupCreateIn,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> KeywordGroupOut:
    group = KeywordGroup(
        user_id=user.id,
        name=payload.name,
        description=payload.description,
        match_mode=payload.match_mode,
        priority=payload.priority,
        is_active=payload.is_active,
        case_sensitive=payload.case_sensitive,
        whole_word=payload.whole_word,
    )
    session.add(group)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Группа с таким названием уже существует") from exc
    await session.commit()
    loaded = (await _load_groups(session, user.id, group.id))[0]
    return KeywordGroupOut.model_validate(loaded)


@groups_router.get("/{group_id}", response_model=KeywordGroupOut)
async def get_group(
    group_id: int,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> KeywordGroupOut:
    groups = await _load_groups(session, user.id, group_id)
    if not groups:
        raise HTTPException(status_code=404, detail="Группа ключевых слов не найдена")
    return KeywordGroupOut.model_validate(groups[0])


@groups_router.patch("/{group_id}", response_model=KeywordGroupOut)
async def update_group(
    group_id: int,
    payload: KeywordGroupUpdateIn,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> KeywordGroupOut:
    group = (
        await session.execute(select(KeywordGroup).where(KeywordGroup.id == group_id, KeywordGroup.user_id == user.id))
    ).scalar_one_or_none()
    if group is None:
        raise HTTPException(status_code=404, detail="Группа ключевых слов не найдена")
    for field, value in payload.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(group, field, value)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Группа с таким названием уже существует") from exc
    loaded = (await _load_groups(session, user.id, group_id))[0]
    return KeywordGroupOut.model_validate(loaded)


@groups_router.delete("/{group_id}", response_model=MessageOut)
async def delete_group(
    group_id: int,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MessageOut:
    group = (
        await session.execute(select(KeywordGroup).where(KeywordGroup.id == group_id, KeywordGroup.user_id == user.id))
    ).scalar_one_or_none()
    if group is None:
        raise HTTPException(status_code=404, detail="Группа ключевых слов не найдена")
    await session.delete(group)
    await session.commit()
    return MessageOut(detail="Группа удалена")


__all__ = ["router", "groups_router", "Query"]

