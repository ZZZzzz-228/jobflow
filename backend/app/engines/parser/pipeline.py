"""Message processing pipeline: keywords -> extraction -> deduplication."""

from __future__ import annotations

import time
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import as_utc, utcnow
from app.db.models import JobSource, ParserLog, Source, TelegramMessage
from app.engines.contracts import KeywordMatchResult, ParsedJob, ProcessOutcome
from app.engines.dedup.deduplicator import Deduplicator
from app.engines.keywords.matcher import default_rules, load_rules_for_user, match_keywords
from app.engines.parser.ad_filter import detect_advertisement
from app.engines.parser.extractor import extract_job
from app.engines.parser.queue import MAX_ATTEMPTS
from app.services.ws_manager import publish_event


def _merge_keywords(existing: Any, new_terms: tuple[str, ...]) -> list[str]:
    merged: list[str] = list(existing or [])
    for term in new_terms:
        if term not in merged:
            merged.append(term)
    return merged


class MessageProcessor:
    """Process one stored Telegram message into a Job (or skip it)."""

    def __init__(self, deduplicator: Deduplicator | None = None) -> None:
        self.deduplicator = deduplicator or Deduplicator()

    async def process(self, session: AsyncSession, message: TelegramMessage) -> ProcessOutcome:
        """Run the full pipeline. Never raises for malformed message data."""
        started = time.perf_counter()
        message_id = message.id
        if not message.is_processed and message.attempts >= MAX_ATTEMPTS:
            return ProcessOutcome(message_id=message_id, reason="attempts_exhausted")
        if not message.is_processed and message.retry_at and message.retry_at > utcnow():
            return ProcessOutcome(message_id=message_id, reason="retry_pending")
        try:
            message.retry_at = None
            return await self._process(session, message, started)
        except Exception as exc:  # defensive: API and worker must keep running
            try:
                await session.rollback()
            except Exception:
                pass
            try:
                reloaded = (
                    await session.execute(select(TelegramMessage).where(TelegramMessage.id == message_id))
                ).scalar_one_or_none()
                if reloaded is not None and not reloaded.is_processed:
                    reloaded.attempts += 1
                    reloaded.retry_at = (
                        utcnow() + timedelta(seconds=5 * 2 ** (reloaded.attempts - 1))
                        if reloaded.attempts < MAX_ATTEMPTS else None
                    )
                    reloaded.is_matched = None
                    reloaded.processed_at = None
                    reloaded.error = f"{type(exc).__name__}: {str(exc)[:300]}"
                    session.add(
                        ParserLog(
                            component="parser",
                            level="error",
                            event="message_error",
                            message_id=reloaded.id,
                            source_id=reloaded.source_id,
                            message=f"Ошибка обработки сообщения ({reloaded.attempts}/{MAX_ATTEMPTS}) — {type(exc).__name__}",
                            details={"error_type": type(exc).__name__, "attempt": reloaded.attempts},
                            duration_ms=round((time.perf_counter() - started) * 1000, 2),
                        )
                    )
                    await session.commit()
            except Exception:
                await session.rollback()
                raise
            return ProcessOutcome(
                message_id=message_id,
                matched=False,
                reason=f"error:{type(exc).__name__}",
            )

    async def _process(
        self,
        session: AsyncSession,
        message: TelegramMessage,
        started: float,
    ) -> ProcessOutcome:
        if message.is_processed:
            # Idempotency: a message is processed once; repeated calls must not touch counters or logs.
            existing = (
                await session.execute(
                    select(JobSource.job_id).where(JobSource.message_id == message.id).limit(1)
                )
            ).scalar_one_or_none()
            return ProcessOutcome(
                message_id=message.id,
                job_id=existing,
                matched=bool(message.is_matched),
                reason="already_processed",
                relevance_score=float(message.relevance_score or 0.0),
            )
        source: Source | None = None
        if message.source_id is not None:
            source = (
                await session.execute(select(Source).where(Source.id == message.source_id))
            ).scalar_one_or_none()

        source_user_id = source.user_id if source is not None else None
        if source_user_id is None:
            # Fall back to the first user when a message lost its source (should not happen normally).
            from app.db.models import User

            source_user_id = (await session.execute(select(User.id).order_by(User.id.asc()).limit(1))).scalar_one_or_none()
        if source_user_id is None:
            return ProcessOutcome(message_id=message.id, matched=False, reason="no_user")

        raw_text = str(message.text or "")
        ad = detect_advertisement(raw_text)
        if ad.is_ad:
            message.is_processed = True
            message.is_matched = False
            message.processed_at = utcnow()
            message.relevance_score = 0.0
            message.error = None
            session.add(
                ParserLog(
                    component="parser",
                    level="info",
                    event="message_skipped",
                    message_id=message.id,
                    source_id=message.source_id,
                    message="Рекламное сообщение исключено",
                    details={
                        "reason": "advertisement",
                        "signals": list(ad.reasons),
                        "score": ad.score,
                    },
                    duration_ms=round((time.perf_counter() - started) * 1000, 2),
                )
            )
            await session.commit()
            return ProcessOutcome(message_id=message.id, matched=False, reason="advertisement")

        rules = await load_rules_for_user(session, source_user_id)
        fallback_used = False
        if not rules:
            rules = default_rules()
            fallback_used = True
        result: KeywordMatchResult = match_keywords(raw_text, rules)
        if fallback_used:
            result = KeywordMatchResult(
                matched=True if not result.excluded else False,
                excluded=result.excluded,
                matched_terms=result.matched_terms,
                excluded_terms=result.excluded_terms,
                relevance_score=result.relevance_score,
                groups=result.groups,
                used_fallback_no_rules=True,
            )

        now = utcnow()
        if not result.matched or result.excluded:
            message.is_processed = True
            message.is_matched = False
            message.processed_at = now
            message.relevance_score = float(result.relevance_score)
            message.error = None
            session.add(
                ParserLog(
                    component="parser",
                    level="info",
                    event="message_skipped",
                    message_id=message.id,
                    source_id=message.source_id,
                    message=(
                        "Сообщение исключено по стоп-слову"
                        if result.excluded
                        else "Сообщение не прошло фильтр ключевых слов"
                    ),
                    details={
                        "matched_terms": list(result.matched_terms),
                        "excluded_terms": list(result.excluded_terms),
                        "fallback": fallback_used,
                    },
                    duration_ms=round((time.perf_counter() - started) * 1000, 2),
                )
            )
            await session.commit()
            return ProcessOutcome(
                message_id=message.id,
                matched=False,
                excluded=result.excluded,
                reason="excluded" if result.excluded else "no_keywords",
                relevance_score=float(result.relevance_score),
            )

        parsed: ParsedJob = extract_job(message, source, keywords=result)
        dedup = await self.deduplicator.upsert(session, source_user_id, parsed, message, source)

        message.is_processed = True
        message.is_matched = True
        message.processed_at = now
        message.normalized_text = parsed.normalized_text
        message.text_hash = parsed.text_hash
        message.relevance_score = float(result.relevance_score)
        message.matched_keywords = list(result.matched_terms)
        message.error = None

        if source is not None:
            source.messages_total = int(source.messages_total or 0) + 1
            if dedup.created:
                source.jobs_total = int(source.jobs_total or 0) + 1
            source.last_message_id = max(int(source.last_message_id or 0), int(message.telegram_message_id or 0))
            published = as_utc(message.published_at) if message.published_at is not None else now
            if source.last_message_at is None or published > as_utc(source.last_message_at):
                source.last_message_at = published
            source.last_error = None

        from app.db.models import Job

        job = await session.get(Job, dedup.job_id)
        if job is not None:
            job.matched_keywords = _merge_keywords(job.matched_keywords, result.matched_terms)
            if dedup.created:
                job.relevance_score = max(float(job.relevance_score or 0.0), float(result.relevance_score))
                job.source_id = source.id if source is not None else job.source_id
                job.primary_message_id = message.id

        event = "job.created" if dedup.created else "job.updated" if dedup.merged else "message.processed"
        session.add(
            ParserLog(
                component="parser",
                level="info",
                event="job_created" if dedup.created else "job_merged",
                message_id=message.id,
                job_id=dedup.job_id,
                source_id=message.source_id,
                message=(
                    f"Создана вакансия #{dedup.job_id}"
                    if dedup.created
                    else f"Публикация добавлена к вакансии #{dedup.job_id} (сходство {dedup.similarity:.2f})"
                ),
                details={
                    "created": dedup.created,
                    "merged": dedup.merged,
                    "similarity": dedup.similarity,
                    "matched_terms": list(result.matched_terms),
                    "fallback": fallback_used,
                },
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
            )
        )
        await session.commit()
        try:
            await publish_event(
                event,
                {
                    "job_id": dedup.job_id,
                    "message_id": message.id,
                    "source_id": message.source_id,
                    "created": dedup.created,
                    "merged": dedup.merged,
                },
            )
        except Exception:
            pass
        return ProcessOutcome(
            message_id=message.id,
            job_id=dedup.job_id,
            created=dedup.created,
            merged=dedup.merged,
            matched=True,
            reason=None,
            relevance_score=float(result.relevance_score),
        )


__all__ = ["MessageProcessor"]

