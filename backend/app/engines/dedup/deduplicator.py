"""Detect duplicate vacancies and attach additional publications to one Job."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.time import as_utc, utcnow
from app.db.models import Job, JobSource, Source, TelegramMessage
from app.engines.contracts import ParsedJob

RECENT_WINDOW = 500


@dataclass(frozen=True)
class Result:
    """Outcome of an upsert attempt."""

    job_id: int
    created: bool = False
    merged: bool = False
    similarity: float = 1.0


def compute_similarity(parsed: ParsedJob, job: Job) -> float:
    """Return a 0..1 similarity score combining text, title, contact and salary."""
    text_score = 1.0
    if parsed.normalized_text and job.description:
        from app.engines.parser.extractor import normalize_text

        text_score = fuzz.token_set_ratio(parsed.normalized_text, normalize_text(job.original_text or job.description)) / 100.0
    title_score = 1.0
    if parsed.title and job.title:
        title_score = fuzz.token_set_ratio(parsed.title.lower(), job.title.lower()) / 100.0
    contact_score = 1.0
    if parsed.contact and job.contact:
        contact_score = fuzz.ratio(parsed.contact.lower(), job.contact.lower()) / 100.0
    salary_score = 1.0
    if parsed.salary_min is not None and job.salary_min is not None:
        left = (parsed.salary_min, parsed.salary_max if parsed.salary_max is not None else parsed.salary_min)
        right = (job.salary_min, job.salary_max if job.salary_max is not None else job.salary_min)
        if left == right:
            salary_score = 1.0
        else:
            max_value = max(left[1], right[1], 1.0)
            diff = abs(((left[0] + left[1]) / 2) - ((right[0] + right[1]) / 2))
            salary_score = max(0.0, 1.0 - diff / max_value)
    elif (parsed.salary_min is None) != (job.salary_min is None):
        salary_score = 0.8
    combined = (
        text_score * 0.45
        + title_score * 0.25
        + contact_score * 0.15
        + salary_score * 0.15
    )
    return round(max(0.0, min(1.0, combined)), 4)


def _publication_url(message: TelegramMessage, source: Source | None) -> str | None:
    if message.message_url:
        return message.message_url
    if source is not None and message.telegram_message_id:
        return f"https://t.me/{source.username}/{message.telegram_message_id}"
    return None


def _build_job_source(
    job_id: int,
    parsed: ParsedJob,
    message: TelegramMessage,
    source: Source | None,
    *,
    is_primary: bool,
    similarity: float,
) -> JobSource:
    return JobSource(
        job_id=job_id,
        message_id=message.id,
        source_id=source.id if source is not None else None,
        telegram_chat_id=message.telegram_chat_id,
        telegram_message_id=message.telegram_message_id,
        source_username=source.username if source is not None else None,
        source_title=source.title if source is not None else None,
        message_url=_publication_url(message, source),
        published_at=message.published_at,
        original_text=(message.text or parsed.description or "")[:60000] or None,
        is_primary=is_primary,
        similarity=similarity,
    )


class Deduplicator:
    """Fast exact-hash lookup followed by fuzzy similarity among recent jobs."""

    def __init__(self, *, recent_window: int = RECENT_WINDOW) -> None:
        self.recent_window = recent_window

    async def upsert(
        self,
        session: AsyncSession,
        user_id: int,
        parsed: ParsedJob,
        message: TelegramMessage,
        source: Source | None,
    ) -> Result:
        if message.id is None:
            raise ValueError("TelegramMessage must be flushed before deduplication")
        existing_publication = (
            await session.execute(select(JobSource).where(JobSource.message_id == message.id))
        ).scalar_one_or_none()
        if existing_publication is not None:
            # Repeated processing of the same message is a no-op.
            return Result(job_id=existing_publication.job_id, created=False, merged=False, similarity=existing_publication.similarity)

        threshold = float(get_settings().dedup_similarity_threshold)
        target: Job | None = None
        similarity = 1.0
        if parsed.text_hash:
            target = (
                await session.execute(
                    select(Job).where(
                        Job.user_id == user_id,
                        Job.deleted_at.is_(None),
                        Job.normalized_text_hash == parsed.text_hash,
                    ).order_by(Job.id.asc()).limit(1)
                )
            ).scalar_one_or_none()
        if target is None:
            recent_jobs = list(
                (
                    await session.execute(
                        select(Job)
                        .where(Job.user_id == user_id, Job.deleted_at.is_(None))
                        .order_by(Job.id.desc())
                        .limit(self.recent_window)
                    )
                ).scalars().all()
            )
            best_score = 0.0
            best_job: Job | None = None
            for job in recent_jobs:
                score = compute_similarity(parsed, job)
                if score > best_score:
                    best_score = score
                    best_job = job
            if best_job is not None and best_score >= threshold:
                target = best_job
                similarity = best_score
        if target is None:
            return await self._create_job(session, user_id, parsed, message, source)
        return await self._merge_into(session, target, parsed, message, source, similarity)

    async def _create_job(
        self,
        session: AsyncSession,
        user_id: int,
        parsed: ParsedJob,
        message: TelegramMessage,
        source: Source | None,
    ) -> Result:
        now = utcnow()
        published = as_utc(message.published_at) if message.published_at is not None else now
        job = Job(
            user_id=user_id,
            source_id=source.id if source is not None else None,
            primary_message_id=message.id,
            title=parsed.title,
            profession=parsed.profession,
            description=parsed.description,
            salary_min=parsed.salary_min,
            salary_max=parsed.salary_max,
            salary_currency=parsed.salary_currency,
            salary_raw=parsed.salary_raw,
            salary_period=parsed.salary_period,
            salary_axis_usd=parsed.salary_axis_usd,
            employment_type=parsed.employment_type,
            work_format=parsed.work_format,
            location=parsed.location,
            experience=parsed.experience,
            skills=list(parsed.skills) if parsed.skills else None,
            contact=parsed.contact,
            telegram_username=parsed.telegram_username,
            published_at=published,
            discovered_at=now,
            original_url=_publication_url(message, source),
            original_text=message.text,
            normalized_text_hash=parsed.text_hash or None,
            matched_keywords=list(parsed.matched_keywords) if parsed.matched_keywords else None,
            status="new",
            relevance_score=float(parsed.relevance_score or 0.0),
            duplicates_count=0,
            is_duplicate=False,
        )
        session.add(job)
        await session.flush()
        publication = _build_job_source(
            job.id, parsed, message, source, is_primary=True, similarity=1.0
        )
        session.add(publication)
        await session.flush()
        job.primary_publication_id = publication.id
        await session.flush()
        return Result(job_id=job.id, created=True, merged=False, similarity=1.0)

    async def _merge_into(
        self,
        session: AsyncSession,
        job: Job,
        parsed: ParsedJob,
        message: TelegramMessage,
        source: Source | None,
        similarity: float,
    ) -> Result:
        existing_sources = list(
            (
                await session.execute(
                    select(JobSource)
                    .where(JobSource.job_id == job.id)
                    .order_by(JobSource.published_at.asc().nullslast(), JobSource.id.asc())
                )
            ).scalars().all()
        )
        already = any(item.message_id == message.id for item in existing_sources)
        if not already:
            publication = _build_job_source(
                job.id,
                parsed,
                message,
                source,
                is_primary=False,
                similarity=round(similarity, 4),
            )
            session.add(publication)
            await session.flush()
            existing_sources.append(publication)
            job.duplicates_count = int(job.duplicates_count or 0) + 1
            job.is_duplicate = True
            if job.primary_publication_id is None:
                primary = next((item for item in existing_sources if item.is_primary), existing_sources[0])
                job.primary_publication_id = primary.id

        pairs = sorted(
            existing_sources,
            key=lambda item: (
                item.published_at.timestamp() if isinstance(item.published_at, datetime) else float("inf"),
                item.id or 0,
            ),
        )
        earliest = pairs[0] if pairs else None
        if earliest is not None:
            if earliest.message_url:
                job.original_url = earliest.message_url
            if earliest.original_text:
                job.original_text = earliest.original_text

        merged_keywords: list[str] = list(job.matched_keywords or [])
        for term in parsed.matched_keywords:
            if term not in merged_keywords:
                merged_keywords.append(term)
        if merged_keywords:
            job.matched_keywords = merged_keywords
        job.relevance_score = max(float(job.relevance_score or 0.0), float(parsed.relevance_score or 0.0))
        await session.flush()
        return Result(job_id=job.id, created=False, merged=True, similarity=round(similarity, 4))


__all__ = ["Deduplicator", "Result", "compute_similarity"]
