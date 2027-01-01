"""Jobs list with server-side filtering/sorting/pagination, CRUD, favorites and bulk delete."""

from __future__ import annotations

import csv
import io
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import String, and_, cast, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_user, require_admin, resolve_data_owner_id
from app.core.time import parse_iso_datetime, utcnow
from app.db.models import Favorite, HiddenJob, Job, JobActivity
from app.db.session import get_session
from app.schemas.jobs import (
    BulkDeleteIn,
    BulkDeleteOut,
    JobDetailOut,
    JobListOut,
    JobOut,
    JobUpdateIn,
    job_to_detail,
    job_to_out,
)

router = APIRouter(prefix="/jobs", tags=["jobs"])

SORT_FIELDS = {
    "published_at": Job.published_at,
    "salary_axis_usd": Job.salary_axis_usd,
    "salary_min": Job.salary_min,
    "relevance_score": Job.relevance_score,
    "created_at": Job.created_at,
    "title": Job.title,
}

UPDATABLE_FIELDS = {
    "title",
    "profession",
    "description",
    "salary_min",
    "salary_max",
    "salary_currency",
    "salary_raw",
    "salary_period",
    "salary_axis_usd",
    "employment_type",
    "work_format",
    "location",
    "experience",
    "skills",
    "contact",
    "telegram_username",
    "status",
}


def _parse_datetime(value: str | None, field: str, *, end_of_day: bool = False) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parse_iso_datetime(value)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=f"Некорректный формат даты в параметре {field}") from exc
    if end_of_day and len(value.strip()) == 10:
        parsed = parsed.replace(hour=23, minute=59, second=59, microsecond=999_999)
    return parsed


def _viewer_filters(owner_id: int, viewer_id: int, *, only_hidden: bool, only_favorites: bool) -> list:
    """Apply personal visibility before both pagination and CSV export."""
    hidden = Job.id.in_(select(HiddenJob.job_id).where(HiddenJob.user_id == viewer_id))
    conditions = [Job.user_id == owner_id, Job.deleted_at.is_(None), hidden if only_hidden else ~hidden]
    if only_favorites:
        conditions.append(Job.id.in_(select(Favorite.job_id).where(Favorite.user_id == viewer_id)))
    return conditions


def _build_job_filters(
    user_id: int,
    *,
    viewer_id: int,
    q: str | None,
    date_from: str | None,
    date_to: str | None,
    source_id: int | None,
    keyword: str | None,
    salary_from: float | None,
    salary_to: float | None,
    currency: str | None,
    profession: str | None,
    work_format: str | None,
    location: str | None,
    status_filter: str | None,
    only_new: bool,
    only_favorites: bool,
    only_hidden: bool,
    sqlite: bool = False,
) -> list:
    conditions = _viewer_filters(user_id, viewer_id, only_hidden=only_hidden, only_favorites=only_favorites)
    if q:
        pattern = f"%{q.strip().lower()}%"
        conditions.append(
            or_(
                func.lower(func.coalesce(Job.title, "")).like(pattern),
                func.lower(func.coalesce(Job.description, "")).like(pattern),
                func.lower(func.coalesce(Job.contact, "")).like(pattern),
                func.lower(func.coalesce(Job.telegram_username, "")).like(pattern),
            )
        )
    date_from_dt = _parse_datetime(date_from, "date_from")
    date_to_dt = _parse_datetime(date_to, "date_to", end_of_day=True)
    if date_from_dt is not None:
        conditions.append(Job.published_at >= date_from_dt)
    if date_to_dt is not None:
        conditions.append(Job.published_at <= date_to_dt)
    if source_id is not None:
        conditions.append(Job.source_id == source_id)
    if keyword:
        pattern = f"%{keyword.strip().lower()}%"
        # SQLite stores non-ASCII keywords as JSON escapes. Search decoded values.
        if sqlite:
            terms = func.json_each(Job.matched_keywords).table_valued("value")
            keyword_match = select(1).select_from(terms).where(func.lower(terms.c.value).like(pattern)).exists()
        else:
            keyword_match = func.lower(cast(Job.matched_keywords, String)).like(pattern)
        conditions.append(
            or_(
                keyword_match,
                func.lower(func.coalesce(Job.title, "")).like(pattern),
                func.lower(func.coalesce(Job.description, "")).like(pattern),
            )
        )
    if salary_from is not None or salary_to is not None:
        upper = func.coalesce(Job.salary_max, Job.salary_min, Job.salary_axis_usd)
        lower = func.coalesce(Job.salary_min, Job.salary_max, Job.salary_axis_usd)
        if salary_from is not None:
            conditions.append(upper >= salary_from)
        if salary_to is not None:
            conditions.append(lower <= salary_to)
    if currency:
        conditions.append(Job.salary_currency == currency.strip().upper())
    if profession:
        conditions.append(Job.profession == profession.strip().lower())
    if work_format:
        conditions.append(Job.work_format == work_format.strip().lower())
    if location:
        conditions.append(func.lower(func.coalesce(Job.location, "")).like(f"%{location.strip().lower()}%"))
    if status_filter:
        conditions.append(Job.status == status_filter.strip().lower())
    if only_new:
        conditions.append(Job.status == "new")
    return conditions


async def _favorite_ids(session: AsyncSession, user_id: int, job_ids: list[int]) -> set[int]:
    if not job_ids:
        return set()
    rows = await session.execute(
        select(Favorite.job_id).where(Favorite.user_id == user_id, Favorite.job_id.in_(job_ids))
    )
    return set(rows.scalars().all())


@router.get("", response_model=JobListOut)
async def list_jobs(
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    sort: str = Query("published_at"),
    order: Literal["asc", "desc"] = Query("desc"),
    q: str | None = Query(None, max_length=200),
    date_from: str | None = Query(None, max_length=40),
    date_to: str | None = Query(None, max_length=40),
    source_id: int | None = Query(None),
    keyword: str | None = Query(None, max_length=120),
    salary_min: float | None = Query(None, ge=0),
    salary_max: float | None = Query(None, ge=0),
    currency: str | None = Query(None, max_length=8),
    profession: str | None = Query(None, max_length=120),
    work_format: str | None = Query(None, max_length=32),
    location: str | None = Query(None, max_length=160),
    status: str | None = Query(None, max_length=20),
    only_new: bool = Query(False),
    only_favorites: bool = Query(False),
    only_hidden: bool = Query(False),
    responses: Literal["all", "opened", "applied"] | None = Query(None),
) -> JobListOut:
    owner_id = await resolve_data_owner_id(session, user)
    sort_column = SORT_FIELDS.get(sort, Job.published_at)
    conditions = _build_job_filters(
        owner_id,
        viewer_id=user.id,
        q=q,
        date_from=date_from,
        date_to=date_to,
        source_id=source_id,
        keyword=keyword,
        salary_from=salary_min,
        salary_to=salary_max,
        currency=currency,
        profession=profession,
        work_format=work_format,
        location=location,
        status_filter=status,
        only_new=only_new,
        only_favorites=only_favorites,
        only_hidden=only_hidden,
        sqlite=session.get_bind().dialect.name == "sqlite",
    )
    activity_join = and_(JobActivity.job_id == Job.id, JobActivity.user_id == user.id)
    if responses == "opened":
        conditions.extend([JobActivity.opened_at.is_not(None), JobActivity.applied_at.is_(None)])
    elif responses == "applied":
        conditions.append(JobActivity.applied_at.is_not(None))
    elif responses == "all":
        conditions.append(or_(JobActivity.opened_at.is_not(None), JobActivity.applied_at.is_not(None)))
    count_query = select(func.count(Job.id))
    if responses:
        count_query = count_query.join(JobActivity, activity_join)
    total = (await session.execute(count_query.where(*conditions))).scalar_one()
    ordering = sort_column.asc() if order == "asc" else sort_column.desc()
    if order == "desc":
        order_by = [ordering.nulls_last()]
    else:
        order_by = [ordering.nulls_first()]
    if sort != "published_at":
        order_by.append(Job.published_at.desc())
    order_by.append(Job.id.desc())
    statement = (
        select(Job, JobActivity)
        .outerjoin(JobActivity, activity_join)
        .where(*conditions)
        .options(selectinload(Job.publications))
        .order_by(*order_by)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await session.execute(statement)).all()
    favorite_ids = await _favorite_ids(session, user.id, [job.id for job, _ in rows])
    pages = max(1, (total + page_size - 1) // page_size)
    return JobListOut(
        items=[job_to_out(job, is_favorite=job.id in favorite_ids, activity=activity) for job, activity in rows],
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
    )


async def _get_owned_job(session: AsyncSession, job_id: int, user_id: int) -> Job:
    result = await session.execute(
        select(Job)
        .where(Job.id == job_id, Job.user_id == user_id, Job.deleted_at.is_(None))
        .options(selectinload(Job.publications))
    )
    job = result.scalars().unique().one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Вакансия не найдена")
    return job


@router.get("/export")
async def export_jobs_csv(
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    only_favorites: bool = Query(False),
    only_hidden: bool = Query(False),
    status_filter: str | None = Query(None, alias="status", max_length=20),
) -> Response:
    owner_id = await resolve_data_owner_id(session, user)
    conditions = _viewer_filters(owner_id, user.id, only_hidden=only_hidden, only_favorites=only_favorites)
    if status_filter:
        conditions.append(Job.status == status_filter)
    jobs = (
        await session.execute(select(Job).where(*conditions).order_by(Job.published_at.desc()).limit(5000))
    ).scalars().all()
    favorite_ids = await _favorite_ids(session, user.id, [job.id for job in jobs])
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "id", "title", "profession", "salary_min", "salary_max", "salary_currency", "salary_raw",
        "work_format", "location", "experience", "contact", "telegram_username", "published_at",
        "original_url", "status", "is_favorite", "relevance_score",
    ])
    for job in jobs:
        writer.writerow([
            job.id, job.title, job.profession, job.salary_min, job.salary_max, job.salary_currency,
            job.salary_raw, job.work_format, job.location, job.experience, job.contact,
            job.telegram_username, job.published_at.isoformat() if job.published_at else "",
            job.original_url, job.status, job.id in favorite_ids, job.relevance_score,
        ])
    return Response(
        content="\ufeff" + buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="jobs.csv"'},
    )


@router.post("/bulk-delete", response_model=BulkDeleteOut)
async def bulk_delete_jobs(
    payload: BulkDeleteIn,
    user=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> BulkDeleteOut:
    unique_ids = list(dict.fromkeys(payload.ids))
    now = utcnow()
    jobs = (
        await session.execute(
            select(Job).where(Job.user_id == user.id, Job.id.in_(unique_ids), Job.deleted_at.is_(None))
        )
    ).scalars().all()
    for job in jobs:
        job.deleted_at = now
        job.status = "archived"
    await session.commit()
    return BulkDeleteOut(deleted=len(jobs), ids=[job.id for job in jobs])


@router.get("/{job_id}", response_model=JobDetailOut)
async def get_job(
    job_id: int,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> JobDetailOut:
    owner_id = await resolve_data_owner_id(session, user)
    job = await _get_owned_job(session, job_id, owner_id)
    favorite_ids = await _favorite_ids(session, user.id, [job.id])
    activity = await session.get(JobActivity, (user.id, job.id))
    return job_to_detail(job, list(job.publications), is_favorite=job.id in favorite_ids, activity=activity)


@router.post("/{job_id}/activity/{action}")
async def record_activity(
    job_id: int,
    action: Literal["opened", "applied", "undo"],
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, str]:
    owner_id = await resolve_data_owner_id(session, user)
    await _get_owned_job(session, job_id, owner_id)
    if action == "undo":
        await session.execute(
            update(JobActivity)
            .where(JobActivity.user_id == user.id, JobActivity.job_id == job_id)
            .values(applied_at=None)
        )
    else:
        insert = sqlite_insert if session.get_bind().dialect.name == "sqlite" else pg_insert
        values = {"opened_at" if action == "opened" else "applied_at": utcnow()}
        await session.execute(
            insert(JobActivity).values(user_id=user.id, job_id=job_id, **values)
            .on_conflict_do_update(index_elements=["user_id", "job_id"], set_=values)
        )
    await session.commit()
    return {"action": action}


@router.patch("/{job_id}", response_model=JobOut)
async def update_job(
    job_id: int,
    payload: JobUpdateIn,
    user=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> JobOut:
    job = await _get_owned_job(session, job_id, user.id)
    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        if field not in UPDATABLE_FIELDS:
            continue
        setattr(job, field, value)
    if job.salary_min is not None and job.salary_max is not None and job.salary_min > job.salary_max:
        raise HTTPException(status_code=422, detail="salary_min не может быть больше salary_max")
    await session.commit()
    await session.refresh(job, attribute_names=["publications"])
    favorite_ids = await _favorite_ids(session, user.id, [job.id])
    activity = await session.get(JobActivity, (user.id, job.id))
    return job_to_out(job, is_favorite=job.id in favorite_ids, activity=activity)


@router.delete("/{job_id}", status_code=status.HTTP_200_OK)
async def delete_job(
    job_id: int,
    user=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    job = await _get_owned_job(session, job_id, user.id)
    job.deleted_at = utcnow()
    job.status = "archived"
    await session.commit()
    return {"detail": "Вакансия удалена", "id": job_id}


@router.post("/{job_id}/hidden")
async def hide_job(
    job_id: int,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, bool]:
    owner_id = await resolve_data_owner_id(session, user)
    await _get_owned_job(session, job_id, owner_id)
    # Avoid a read-then-insert race if two tabs hide the same job.
    insert = sqlite_insert if session.get_bind().dialect.name == "sqlite" else pg_insert
    await session.execute(
        insert(HiddenJob).values(user_id=user.id, job_id=job_id).on_conflict_do_nothing()
    )
    await session.commit()
    return {"hidden": True}


@router.delete("/{job_id}/hidden")
async def unhide_job(
    job_id: int,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, bool]:
    owner_id = await resolve_data_owner_id(session, user)
    await _get_owned_job(session, job_id, owner_id)
    await session.execute(delete(HiddenJob).where(HiddenJob.user_id == user.id, HiddenJob.job_id == job_id))
    await session.commit()
    return {"hidden": False}


@router.post("/{job_id}/favorite", response_model=JobOut)
async def add_favorite(
    job_id: int,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> JobOut:
    owner_id = await resolve_data_owner_id(session, user)
    job = await _get_owned_job(session, job_id, owner_id)
    existing = (
        await session.execute(select(Favorite).where(Favorite.user_id == user.id, Favorite.job_id == job.id))
    ).scalar_one_or_none()
    if existing is None:
        session.add(Favorite(user_id=user.id, job_id=job.id))
    await session.commit()
    await session.refresh(job, attribute_names=["publications"])
    return job_to_out(job, is_favorite=True, activity=await session.get(JobActivity, (user.id, job.id)))


@router.delete("/{job_id}/favorite", response_model=JobOut)
async def remove_favorite(
    job_id: int,
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> JobOut:
    owner_id = await resolve_data_owner_id(session, user)
    job = await _get_owned_job(session, job_id, owner_id)
    await session.execute(delete(Favorite).where(Favorite.user_id == user.id, Favorite.job_id == job.id))
    await session.commit()
    await session.refresh(job, attribute_names=["publications"])
    return job_to_out(job, is_favorite=False, activity=await session.get(JobActivity, (user.id, job.id)))

