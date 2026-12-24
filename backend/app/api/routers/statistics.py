"""Dashboard and analytics statistics computed in the database."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, resolve_data_owner_id
from app.core.time import utcnow
from app.db.models import CollectorState, Job, JobSource, Source
from app.db.session import get_session
from app.schemas.system import (
    DayCount,
    ProfessionCount,
    SalaryBucket,
    SourceActivity,
    StatisticsOut,
)

router = APIRouter(prefix="/statistics", tags=["statistics"])

SALARY_BUCKETS: list[tuple[str, str, float | None, float | None]] = [
    ("unknown", "Не указана", None, None),
    ("up_to_500", "до $500", 0.0, 500.0),
    ("500_1000", "$500–1000", 500.0, 1000.0),
    ("1000_2000", "$1000–2000", 1000.0, 2000.0),
    ("2000_4000", "$2000–4000", 2000.0, 4000.0),
    ("4000_plus", "$4000+", 4000.0, None),
]


async def _collect_statistics(session: AsyncSession, user_id: int, days: int) -> StatisticsOut:
    now = utcnow()
    today_start = datetime(now.year, now.month, now.day, tzinfo=UTC)
    period_start = today_start - timedelta(days=days - 1)
    job_base = [Job.user_id == user_id, Job.deleted_at.is_(None)]

    total_jobs = (await session.execute(select(func.count(Job.id)).where(*job_base))).scalar_one()
    new_jobs = (
        await session.execute(
            select(func.count(Job.id)).where(*job_base, Job.status == "new")
        )
    ).scalar_one()
    unique_jobs = (
        await session.execute(
            select(func.count(Job.id)).where(*job_base, Job.is_duplicate.is_(False))
        )
    ).scalar_one()
    duplicate_publications = (
        await session.execute(
            select(func.coalesce(func.sum(Job.duplicates_count), 0)).where(*job_base)
        )
    ).scalar_one()
    jobs_today = (
        await session.execute(
            select(func.count(Job.id)).where(*job_base, Job.discovered_at >= today_start)
        )
    ).scalar_one()

    source_base = [Source.user_id == user_id, Source.deleted_at.is_(None)]
    sources_total = (await session.execute(select(func.count(Source.id)).where(*source_base))).scalar_one()
    sources_active = (
        await session.execute(
            select(func.count(Source.id)).where(*source_base, Source.status == "active")
        )
    ).scalar_one()

    collector = (
        await session.execute(select(CollectorState).where(CollectorState.id == 1))
    ).scalar_one_or_none()
    active_parsers = 1 if collector is not None and collector.status in ("running", "starting") else 0

    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        day_expr = func.to_char(func.date_trunc("day", Job.discovered_at), "YYYY-MM-DD")
    else:
        day_expr = func.strftime("%Y-%m-%d", Job.discovered_at)
    day_rows = (
        await session.execute(
            select(day_expr.label("day"), func.count(Job.id))
            .where(*job_base, Job.discovered_at >= period_start)
            .group_by(day_expr)
        )
    ).all()
    day_counts = {str(row[0]): int(row[1]) for row in day_rows}
    jobs_by_day: list[DayCount] = []
    for offset in range(days):
        day = (period_start + timedelta(days=offset)).date().isoformat()
        jobs_by_day.append(DayCount(date=day, count=day_counts.get(day, 0)))

    profession_rows = (
        await session.execute(
            select(Job.profession, func.count(Job.id).label("cnt"))
            .where(*job_base, Job.profession.is_not(None))
            .group_by(Job.profession)
            .order_by(func.count(Job.id).desc())
            .limit(10)
        )
    ).all()
    top_professions = [
        ProfessionCount(profession=str(row[0]), count=int(row[1])) for row in profession_rows
    ]

    distribution: list[SalaryBucket] = []
    for key, label, low, high in SALARY_BUCKETS:
        if key == "unknown":
            condition = Job.salary_axis_usd.is_(None)
        elif high is None:
            condition = Job.salary_axis_usd >= low
        else:
            condition = (Job.salary_axis_usd >= low) & (Job.salary_axis_usd < high)
        count = (await session.execute(select(func.count(Job.id)).where(*job_base, condition))).scalar_one()
        distribution.append(SalaryBucket(bucket=key, bucket_label=label, count=int(count)))

    activity_rows = (
        await session.execute(
            select(Source)
            .where(*source_base)
            .order_by(Source.last_message_at.desc().nullslast(), Source.id.asc())
            .limit(20)
        )
    ).scalars().all()
    source_activity = [
        SourceActivity(
            source_id=source.id,
            username=source.username,
            title=source.title,
            status=source.status,
            messages_total=source.messages_total,
            jobs_total=source.jobs_total,
            last_message_at=source.last_message_at,
        )
        for source in activity_rows
    ]

    publications_total = (
        await session.execute(
            select(func.count(JobSource.id)).join(Job, Job.id == JobSource.job_id).where(*job_base)
        )
    ).scalar_one()
    new_publications = (
        await session.execute(
            select(func.count(JobSource.id))
            .join(Job, Job.id == JobSource.job_id)
            .where(*job_base, func.coalesce(JobSource.published_at, Job.published_at) >= today_start)
        )
    ).scalar_one()

    return StatisticsOut(
        total_jobs=int(total_jobs),
        new_jobs=int(new_jobs),
        unique_jobs_count=int(unique_jobs),
        duplicates_count=int(duplicate_publications or 0),
        jobs_today=int(jobs_today),
        sources_total=int(sources_total),
        sources_active=int(sources_active),
        active_parsers=active_parsers,
        days=days,
        generated_at=now,
        jobs_by_day=jobs_by_day,
        top_professions=top_professions,
        salary_distribution=distribution,
        source_activity=source_activity,
        new_publications=int(new_publications),
        publications_total=int(publications_total),
    )


@router.get("", response_model=StatisticsOut)
async def get_statistics(
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    days: int = Query(14, ge=1, le=90),
) -> StatisticsOut:
    owner_id = await resolve_data_owner_id(session, user)
    return await _collect_statistics(session, owner_id, days)


@router.get("/dashboard", response_model=StatisticsOut)
async def get_dashboard(
    user=Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    days: int = Query(7, ge=1, le=90),
) -> StatisticsOut:
    owner_id = await resolve_data_owner_id(session, user)
    return await _collect_statistics(session, owner_id, days)


__all__ = ["router"]

