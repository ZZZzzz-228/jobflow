"""Tests for the keyword matcher, salary extractor, parser, dedup and pipeline."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import Job, JobSource, Keyword, KeywordGroup, ParserLog, Source, TelegramMessage
from app.engines.contracts import KeywordRule
from app.engines.dedup.deduplicator import Deduplicator
from app.engines.keywords.matcher import default_rules, load_rules_for_user, match_keywords
from app.engines.parser.ad_filter import detect_advertisement
from app.engines.parser.extractor import extract_job, normalize_text, text_hash
from app.engines.parser.pipeline import MessageProcessor
from app.engines.salary.extractor import extract_salary
from tests.conftest import create_message, create_source


def _rule(value, kind="positive", **kwargs):
    return KeywordRule(value=value, kind=kind, **kwargs)


def test_keyword_any_and_all_modes():
    rules = [
        _rule("python", group_id=1, group_name="Группа", group_match_mode="any"),
        _rule("django", group_id=1, group_name="Группа", group_match_mode="any"),
    ]
    assert match_keywords("Ищем Python-разработчика", rules).matched is True
    assert match_keywords("Ищем Java-разработчика", rules).matched is False

    all_rules = [
        _rule("python", group_id=1, group_match_mode="all"),
        _rule("django", group_id=1, group_match_mode="all"),
    ]
    partial = match_keywords("Нужен Python разработчик", all_rules)
    assert partial.matched is False
    full = match_keywords("Нужен Python разработчик, Django и SQL", all_rules)
    assert full.matched is True
    assert len(full.matched_terms) == 2


def test_keyword_negative_excludes_always():
    rules = [
        _rule("python", group_id=1, group_name="IT"),
        _rule("junior", kind="negative", group_id=1, group_name="IT"),
    ]
    excluded = match_keywords("Python junior разработчик", rules)
    assert excluded.excluded is True
    assert excluded.matched is False
    assert "junior" in excluded.excluded_terms
    ok = match_keywords("Python senior разработчик", rules)
    assert ok.matched is True and not ok.excluded


def test_keyword_synonyms_wordforms_and_case():
    rules = [
        _rule("разработчик", synonyms=("программист", "developer"), group_id=1, group_name="Разработка"),
    ]
    assert match_keywords("Требуется разработчик", rules).matched
    assert match_keywords("Требуется разработчики", rules).matched  # Russian wordform
    assert match_keywords("Требуется DEVELOPERS", rules).matched
    assert match_keywords("Требуется программист", rules).matched  # synonym
    assert not match_keywords("Требуется менеджер", rules).matched

    case_sensitive = [_rule("Python", case_sensitive=True, group_id=1)]
    assert not match_keywords("Нужен python", case_sensitive).matched
    assert match_keywords("Нужен Python", case_sensitive).matched


def test_keyword_whole_word_and_weights():
    whole = [_rule("java", whole_word=True, group_id=1)]
    assert not match_keywords("Напишите на javascript", whole).matched
    assert match_keywords("Нужен java разработчик", whole).matched

    weighted = [
        _rule("python", group_id=1, weight=3.0),
        _rule("django", group_id=1, weight=1.0),
    ]
    result = match_keywords("Python и Django", weighted)
    assert 0.0 < result.relevance_score <= 1.0
    assert result.relevance_score >= 0.9


def test_keyword_disabled_rules_and_fallback():
    rules = [_rule("python", is_active=False, group_id=1)]
    result = match_keywords("Python", rules)
    assert result.matched is True
    assert result.used_fallback_no_rules is True

    group_off = [_rule("python", group_is_active=False, group_id=1)]
    assert match_keywords("Java", group_off).used_fallback_no_rules is True

    fallback = match_keywords("Ищем дизайнера на удаленке", default_rules())
    assert fallback.matched is True
    assert "дизайнер" in " ".join(fallback.matched_terms) or fallback.matched_terms


def test_salary_formats_extraction():
    cases = {
        "$2000": ("USD", 2000.0),
        "2000 USD": ("USD", 2000.0),
        "1500–2500 EUR": ("EUR", 1500.0),
        "От 100 000 рублей": ("RUB", 100000.0),
        "до 300 000 ₽": ("RUB", 300000.0),
        "200-300 тыс. руб.": ("RUB", 200000.0),
        "100k-150k USD": ("USD", 100000.0),
        "$5k": ("USD", 5000.0),
        "50 000 - 80 000 ₽ в месяц": ("RUB", 50000.0),
        "30 000 ₽/мес": ("RUB", 30000.0),
        "1500 EUR net": ("EUR", 1500.0),
        "90 000 KZT": ("KZT", 90000.0),
        "€2.500": ("EUR", 2500.0),
        "250000 RUB gross": ("RUB", 250000.0),
    }
    for text, (currency, minimum) in cases.items():
        salary = extract_salary(text)
        assert salary.currency == currency, text
        assert salary.min_amount == minimum, text
        assert salary.raw, text
        assert salary.axis_usd is not None and salary.axis_usd > 0, text
    hourly = extract_salary("$30/час")
    assert hourly.period == "hour" and hourly.axis_usd == 4800.0
    monthly = extract_salary("50 000 - 80 000 ₽ в месяц")
    assert monthly.max_amount == 80000.0
    assert monthly.period == "month"
    assert extract_salary("Просто вакансия без денег").raw is None
    assert extract_salary("").axis_usd is None


def test_extract_salary_understands_shifts_and_ignores_service_noise():
    shift = extract_salary("Оплата: **3 500 ₽ за смену**")
    assert shift.currency == "RUB" and shift.min_amount == 3500.0 and shift.max_amount == 3500.0
    assert shift.period == "shift" and shift.raw == "3 500 ₽"
    assert shift.axis_usd == round(3500 * 0.011 * 15.0, 2)
    week = extract_salary("20 000 ₽ в неделю")
    assert week.period == "week" and week.raw == "20 000 ₽"
    labeled = extract_salary("**Зарплата:** 47 900 руб.")
    assert labeled.raw == "47 900 руб." and labeled.min_amount == 47900.0 and "**" not in (labeled.raw or "")
    salary_first = extract_salary("График 5/2, заработная плата 60 000 ₽")
    assert salary_first.min_amount == 60000.0 and salary_first.max_amount == 60000.0
    assert salary_first.period is None and salary_first.axis_usd == 660.0
    assert extract_salary("- график работы 5/2, полная удаленка").raw is None
    assert extract_salary("• Опыт работы на аналогичной должности от 2 лет.").raw is None
    assert extract_salary("• [Ростов-на-Дону](https://finder.work/vacancies/rostov?utm_content=20261216)").raw is None


def test_advertisement_filter_marks_ads_but_keeps_vacancies():
    ad_texts = (
        "[**Планируйте путешествия**](https://ya.cc/t/abc/?erid=123456)",
        "Сертификаты на 3 000 рублей. [Присоединиться к игре](https://l.mts.ru/game)",
        "Подпишись – пригодится / https://t.me/+fOVN7MUKcT5jYmNi / erid: 2W5zFHC5NHY",
        "Подробности → [ссылка](https://tochka.com/rko/letspay/?utm_source_tg&utm_medium=seeding&utm_campaign=ved)",
        "Разыграем призы! Подписывайся на канал, промокод внутри.",
    )
    for text in ad_texts:
        assert detect_advertisement(text).is_ad, text
    vacancy_texts = (
        "Ищем Python разработчика, удалённо, $2000 в месяц. Контакт @hr_py",
        "Ищем Performance-маркетолога по таргетинговой рекламе. Откликнуться: "
        "https://finder.work/vacancies/38960033?utm_source=telegram&utm_medium=messenger",
        "Создание рекламных видеороликов для бренда, зарплата 80 000 ₽",
        "Менеджер по продажам. Возможность развития и обучения. Скидка 30% на продукцию.",
    )
    for text in vacancy_texts:
        assert not detect_advertisement(text).is_ad, text


def test_extract_job_fields_and_missing_data():
    message = type("M", (), {"text": (
        "Вакансия: Python разработчик\n"
        "Формат: удалённо, можно из офиса\n"
        "Зарплата: 150 000 – 200 000 ₽ в месяц\n"
        "Требования: Python, Django, PostgreSQL, Docker, опыт от 2 лет\n"
        "Контакты: @dev_hr"
    )})()
    parsed = extract_job(message, None)
    assert parsed.title == "Python разработчик"
    assert parsed.profession == "developer"
    assert parsed.salary_min == 150000.0 and parsed.salary_max == 200000.0
    assert parsed.salary_currency == "RUB" and parsed.salary_period == "month"
    assert parsed.salary_axis_usd is not None
    assert parsed.work_format == "remote"
    assert "python" in parsed.skills and "django" in parsed.skills
    assert parsed.experience and "2" in parsed.experience
    assert parsed.contact and "@dev_hr" in parsed.contact
    assert parsed.telegram_username == "dev_hr"
    assert parsed.text_hash == text_hash(parsed.normalized_text)

    marked = type("M", (), {"text": (
        "**[**Python разработчик**](https://example.com/vacancy/1)**\n"
        "**Зарплата:** 60 000 руб.\n"
        "Откликнуться: [https://finder.work/vacancies/1](https://finder.work/vacancies/1)"
    )})()
    cleaned = extract_job(marked, None)
    assert cleaned.title == "Python разработчик"
    assert "**" not in (cleaned.title or "") and "[" not in (cleaned.title or "")
    assert cleaned.salary_raw == "60 000 руб."
    assert cleaned.contact is None

    empty = type("M", (), {"text": "Дизайнер интерфейсов, всё обсуждаем"})()
    bare = extract_job(empty, None)
    assert bare.salary_min is None and bare.salary_raw is None
    assert bare.contact is None and bare.telegram_username is None
    assert bare.work_format == "unknown"
    assert bare.profession == "designer"

    # Source username is never substituted into the contact handle.
    source = type("S", (), {"username": "python_jobs"})()
    no_contact = extract_job(empty, source)
    assert no_contact.telegram_username is None


def test_normalize_text_strips_emoji_and_urls():
    normalized = normalize_text("🔥  Привет   МИР\nhttps://example.com/abc  Ёлка")
    assert normalized == "привет мир елка"
    assert text_hash("abc") == text_hash("abc") and len(text_hash("abc")) == 64


async def _seed_rules(session: AsyncSession, user_id: int) -> None:
    group = KeywordGroup(user_id=user_id, name="IT", match_mode="any", priority=10)
    session.add(group)
    await session.flush()
    session.add(Keyword(user_id=user_id, group_id=group.id, value="python", kind="positive"))
    session.add(Keyword(user_id=user_id, group_id=group.id, value="стажер", kind="negative"))
    await session.commit()


async def test_load_rules_for_user(session_factory: async_sessionmaker[AsyncSession], user):
    async with session_factory() as session:
        await _seed_rules(session, user.id)
        rules = await load_rules_for_user(session, user.id)
        assert {rule.value for rule in rules} == {"python", "стажер"}
        assert any(rule.kind == "negative" for rule in rules)


async def test_deduplicator_exact_and_similar_merge(session_factory: async_sessionmaker[AsyncSession], user):
    async with session_factory() as session:
        source_a = await create_source(session, user.id, "python_jobs")
        source_b = await create_source(session, user.id, "back_vacancies")
        msg_a = await create_message(session, source_a, telegram_message_id=10, text="Python developer remote $2000")
        msg_b = await create_message(
            session, source_b, telegram_message_id=11, text="Python developer remote $2000"
        )
        dedup = Deduplicator()
        first = await dedup.upsert(session, user.id, extract_job(msg_a, source_a), msg_a, source_a)
        assert first.created is True
        second = await dedup.upsert(session, user.id, extract_job(msg_b, source_b), msg_b, source_b)
        assert second.job_id == first.job_id and second.merged is True
        assert await session.get(Job, first.job_id) is not None
        await session.commit()
        job = await session.get(Job, first.job_id)
        assert job.duplicates_count == 1 and job.is_duplicate is True
        pubs = (await session.execute(select(JobSource).where(JobSource.job_id == job.id))).scalars().all()
        assert len(pubs) == 2
        assert sum(1 for p in pubs if p.is_primary) == 1
        assert job.primary_publication_id == next(p.id for p in pubs if p.is_primary)
        # Repeated processing of the same message adds nothing.
        again = await dedup.upsert(session, user.id, extract_job(msg_b, source_b), msg_b, source_b)
        assert again.merged is False and again.created is False
        await session.commit()
        count = (await session.execute(select(func.count(JobSource.id)))).scalar_one()
        assert count == 2


async def test_pipeline_creates_merges_and_skips(session_factory: async_sessionmaker[AsyncSession], db_session, user):
    async with session_factory() as session:
        await _seed_rules(session, user.id)
        source_a = await create_source(session, user.id, "python_jobs")
        source_b = await create_source(session, user.id, "more_python")
        now = datetime.now(UTC)
        msg1 = await create_message(
            session, source_a, telegram_message_id=21,
            text="Ищем Python разработчика, удалённо, $2000 в месяц. Контакт @hr_py",
            published_at=now - timedelta(hours=3),
        )
        skipped = await create_message(
            session, source_a, telegram_message_id=22, text="Продам велосипед недорого", published_at=now
        )
        excluded = await create_message(
            session, source_a, telegram_message_id=23, text="Python стажер без оплаты", published_at=now
        )
        processor = MessageProcessor()
        skipped_id = skipped.id
        outcome = await processor.process(session, msg1)
        assert outcome.created is True and outcome.matched is True
        outcome_skip = await processor.process(session, skipped)
        assert outcome_skip.matched is False and outcome_skip.reason == "no_keywords"
        outcome_excl = await processor.process(session, excluded)
        assert outcome_excl.excluded is True
        # Second call for processed message is idempotent.
        source_a_id = source_a.id
        repeat = await processor.process(session, msg1)
        assert repeat.created is False and repeat.job_id == outcome.job_id
        assert repeat.reason == "already_processed" and repeat.merged is False
        # Repeating the call again must not touch counters or logs either.
        before_total = (await session.get(Source, source_a_id)).messages_total
        logs_before = len((await session.execute(select(ParserLog))).scalars().all())
        assert (await processor.process(session, msg1)).reason == "already_processed"
        await session.refresh(await session.get(Source, source_a_id))
        assert (await session.get(Source, source_a_id)).messages_total == before_total
        assert len((await session.execute(select(ParserLog))).scalars().all()) == logs_before

        msg2 = await create_message(
            session, source_b, telegram_message_id=24,
            text="Ищем Python разработчика, удалённо, $2000 в месяц. Контакт @hr_py",
            published_at=now - timedelta(hours=1),
        )
        merged = await processor.process(session, msg2)
        assert merged.merged is True and merged.job_id == outcome.job_id and merged.created is False

        source_a_id = source_a.id
        session.expire_all()
        job = await session.get(Job, outcome.job_id)
        assert job is not None and job.title
        assert job.duplicates_count == 1
        assert job.original_url is not None and "/21" in job.original_url
        pubs = (await session.execute(select(JobSource).where(JobSource.job_id == job.id))).scalars().all()
        assert len(pubs) == 2
        assert job.primary_publication_id in {p.id for p in pubs}
        logs = (await session.execute(select(ParserLog))).scalars().all()
        events = {log.event for log in logs}
        assert {"job_created", "message_skipped", "job_merged"} <= events
        assert any(log.message_id == skipped_id for log in logs)
        refreshed_a = await session.get(Source, source_a_id)
        # Only the matched message is counted; skipped/excluded/repeated ones must not inflate the counter.
        assert refreshed_a.messages_total == 1 and refreshed_a.jobs_total == 1
        assert refreshed_a.last_message_id == 21


async def test_pipeline_skips_advertisements(session_factory: async_sessionmaker[AsyncSession], db_session, user):
    async with session_factory() as session:
        await _seed_rules(session, user.id)
        source = await create_source(session, user.id, "promo_mix")
        source_id = source.id
        ad = await create_message(
            session,
            source,
            telegram_message_id=901,
            text="Ищем Python разработчика! [**Подать заявку**](https://ya.cc/t/abc/?erid=j1SUmoZM3YKHkMR9T)",
        )
        processor = MessageProcessor()
        ad_id = ad.id
        outcome = await processor.process(session, ad)
        assert outcome.matched is False and outcome.reason == "advertisement"
        session.expire_all()
        fresh = await session.get(TelegramMessage, ad_id)
        assert fresh.is_processed is True and fresh.is_matched is False
        logs = (await session.execute(select(ParserLog).where(ParserLog.message_id == ad_id))).scalars().all()
        assert any(log.event == "message_skipped" and "Рекламное сообщение исключено" in log.message for log in logs)
        jobs = (await session.execute(select(Job))).scalars().all()
        assert all(job.primary_message_id != ad_id for job in jobs)
        source = await session.get(Source, source_id)
        assert source is not None and source.messages_total == 0 and source.jobs_total == 0


async def test_pipeline_bad_message_records_error(session_factory: async_sessionmaker[AsyncSession], user):
    async with session_factory() as session:
        await _seed_rules(session, user.id)
        source = await create_source(session, user.id, "python_jobs")
        message = await create_message(session, source, telegram_message_id=31, text="Python developer")
        await session.commit()
        message_id = message.id
        processor = MessageProcessor()

        async def boom(*args, **kwargs):
            raise RuntimeError("boom")

        processor.deduplicator.upsert = boom  # type: ignore[method-assign]
        outcome = await processor.process(session, message)
        assert outcome.matched is False and outcome.reason == "error:RuntimeError"
        session.expire_all()
        fresh = await session.get(TelegramMessage, message_id)
        assert fresh.is_processed is False and fresh.error and "RuntimeError" in fresh.error
        assert fresh.attempts == 1 and fresh.retry_at is not None and fresh.processed_at is None
        assert (await processor.process(session, fresh)).reason == "retry_pending"
        logs = (await session.execute(select(ParserLog).where(ParserLog.level == "error"))).scalars().all()
        assert logs

