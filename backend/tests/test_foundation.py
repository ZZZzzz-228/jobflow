"""Configuration, security helpers, schema and migration integrity checks."""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import redact_secrets
from app.core.security import (
    TokenError,
    create_token,
    decode_token,
    decrypt_secret,
    encrypt_secret,
    hash_password,
    verify_password,
)
from app.core.time import parse_iso_datetime, to_timezone, utcnow
from app.db.models import (
    CollectorState,
    Favorite,
    HiddenJob,
    Job,
    JobSource,
    Keyword,
    KeywordGroup,
    ParserLog,
    SearchQuery,
    Source,
    SourceCandidate,
    TelegramAuthFlow,
    TelegramCredential,
    TelegramMessage,
    User,
    UserSettings,
)
from tests.conftest import TEST_PASSWORD, create_job, create_message, create_source

REQUIRED_TABLES = {
    "users",
    "sources",
    "source_candidates",
    "messages",
    "jobs",
    "job_sources",
    "keywords",
    "keyword_groups",
    "search_queries",
    "favorites",
    "hidden_jobs",
    "parser_logs",
    "collector_state",
    "user_settings",
    "telegram_credentials",
    "telegram_auth_flows",
}

BACKEND_DIR = Path(__file__).resolve().parents[1]


def test_settings_defaults_and_csv_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ('DATABASE_URL', 'REDIS_URL', 'FRONTEND_ORIGINS', 'DISCOVERY_CATALOG_URLS'):
        monkeypatch.delenv(key, raising=False)
    settings = Settings(_env_file=None, app_env="development")
    assert settings.resolved_database_url.startswith("sqlite+aiosqlite:///")
    assert settings.telegram_api_id is None
    assert settings.cors_origins == [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://tauri.localhost",
        "https://tauri.localhost",
    ]
    csv = Settings(_env_file=None, frontend_origins="https://a.example, https://b.example")
    assert csv.cors_origins == ["https://a.example", "https://b.example"]


def test_production_requires_database_url() -> None:
    settings = Settings(_env_file=None, app_env="production", database_url="")
    with pytest.raises(RuntimeError):
        _ = settings.resolved_database_url


def test_password_hash_and_verify() -> None:
    digest = hash_password(TEST_PASSWORD)
    assert digest != TEST_PASSWORD
    assert verify_password(TEST_PASSWORD, digest)
    assert not verify_password("wrong-password", digest)
    with pytest.raises(ValueError):
        hash_password("short")


def test_jwt_roundtrip_and_type_check() -> None:
    access = create_token(42, "access")
    payload = decode_token(access, expected_type="access")
    assert payload["sub"] == "42"
    assert payload["type"] == "access"
    with pytest.raises(TokenError):
        decode_token(access, expected_type="refresh")
    with pytest.raises(TokenError):
        decode_token(access + "tampered")
    expired = create_token(42, "access", expires_delta=timedelta(seconds=-5))
    with pytest.raises(TokenError):
        decode_token(expired)


def test_secret_encryption_roundtrip() -> None:
    ciphertext = encrypt_secret("super-secret-api-hash")
    assert ciphertext != "super-secret-api-hash"
    assert decrypt_secret(ciphertext) == "super-secret-api-hash"
    with pytest.raises(ValueError):
        decrypt_secret("not-a-valid-token")


def test_utc_helpers() -> None:
    naive = datetime(2026, 1, 2, 3, 4, 5)
    aware = parse_iso_datetime("2026-01-02T03:04:05Z")
    assert aware.tzinfo is UTC
    local = to_timezone(naive, "Asia/Krasnoyarsk")
    assert local.utcoffset() == timedelta(hours=7)
    assert local.hour == 10
    assert utcnow().tzinfo is UTC
    assert to_timezone(datetime(2026, 1, 1, tzinfo=timezone(timedelta(hours=3))), "Invalid/Zone").tzinfo is UTC


def test_log_redaction_hides_credentials() -> None:
    line = "login api_hash=abcdef123 phone=+79991234567 token=XYZ password=hunter2"
    cleaned = redact_secrets(line)
    assert "abcdef123" not in cleaned
    assert "79991234567" not in cleaned
    assert "XYZ" not in cleaned and "hunter2" not in cleaned
    assert "api_hash=***" in cleaned


async def test_schema_contains_all_required_tables(db_session: AsyncSession) -> None:
    names = (await db_session.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))).scalars().all()
    assert REQUIRED_TABLES <= set(names)
    # Every model imported here is mapped to a real table
    for model in (
        User, UserSettings, Source, SourceCandidate, TelegramMessage, Job, JobSource, Keyword, KeywordGroup,
        SearchQuery, Favorite, HiddenJob, ParserLog, CollectorState, TelegramCredential, TelegramAuthFlow,
    ):
        assert model.__tablename__ in names


async def test_full_entity_graph_roundtrip(db_session: AsyncSession, user: User) -> None:
    source = await create_source(db_session, user.id, "pythonjobs")
    job = await create_job(db_session, user.id, source, extra={"normalized_text_hash": "abc"})
    message = await create_message(db_session, source, telegram_message_id=77)
    db_session.add(Favorite(user_id=user.id, job_id=job.id))
    group = KeywordGroup(user_id=user.id, name="Python Development", match_mode="any", priority=10)
    db_session.add(group)
    await db_session.flush()
    db_session.add(Keyword(user_id=user.id, group_id=group.id, value="Python", kind="positive", synonyms=["питон"]))
    db_session.add(
        Keyword(user_id=user.id, group_id=group.id, value="Курсы Python", kind="negative")
    )
    db_session.add(
        SearchQuery(user_id=user.id, query="Работа Python")
    )
    db_session.add(
        SourceCandidate(user_id=user.id, username="pythonjobs", status="verified", matched_query="Работа Python")
    )
    db_session.add(ParserLog(component="parser", event="message_processed", message_id=message.id, job_id=job.id))
    db_session.add(CollectorState(id=1, status="running"))
    db_session.add(
        TelegramCredential(user_id=user.id, api_id=12345, api_hash_encrypted=encrypt_secret("hash"), phone="+79990001122")
    )
    await db_session.commit()

    stored_job = (await db_session.execute(select(Job).where(Job.id == job.id))).scalar_one()
    assert stored_job.published_at.tzinfo is not None
    assert stored_job.discovered_at.tzinfo == UTC
    publications = (await db_session.execute(select(JobSource).where(JobSource.job_id == job.id))).scalars().all()
    assert len(publications) == 1
    assert publications[0].telegram_message_id is not None
    assert publications[0].source_username == "pythonjobs"
    assert (await db_session.execute(select(func.count(Favorite.id)))).scalar_one() == 1
    stored_settings = (await db_session.execute(select(UserSettings).where(UserSettings.user_id == user.id))).scalar_one()
    assert stored_settings.timezone == "Asia/Krasnoyarsk"


async def test_unique_constraints_prevent_duplicates(db_session: AsyncSession, user: User) -> None:
    user_id = user.id
    source = await create_source(db_session, user_id, "designjobs")
    message = await create_message(db_session, source, telegram_message_id=500)
    source_id, chat_id = source.id, message.telegram_chat_id
    await db_session.commit()
    duplicate = TelegramMessage(
        source_id=source_id,
        telegram_chat_id=chat_id,
        telegram_message_id=500,
        text="duplicate",
        published_at=utcnow(),
    )
    db_session.add(duplicate)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()

    db_session.add(Source(user_id=user_id, username="designjobs", status="active"))
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


async def test_soft_delete_keeps_row(db_session: AsyncSession, user: User) -> None:
    user_id = user.id
    source = await create_source(db_session, user_id, "temp_source")
    source.deleted_at = utcnow()
    source.status = "deleted"
    await db_session.commit()
    count = (await db_session.execute(select(func.count(Source.id)).where(Source.status == "deleted"))).scalar_one()
    assert count == 1
    fetched = (await db_session.execute(select(Source).where(Source.id == source.id))).scalar_one()
    assert fetched.is_deleted


def test_alembic_migration_upgrade_and_downgrade(tmp_path: Path) -> None:
    db_file = tmp_path / "migrated.db"
    env = os.environ.copy()
    env.update(
        {
            "APP_ENV": "test",
            "DATABASE_URL": f"sqlite+aiosqlite:///{db_file.as_posix()}",
            "DATA_DIR": str(tmp_path),
        }
    )
    cmd = [sys.executable, "-m", "alembic"]
    for args in (["upgrade", "head"], ["downgrade", "base"]):
        result = subprocess.run(cmd + args, cwd=BACKEND_DIR, env=env, capture_output=True, text=True, timeout=120)
        assert result.returncode == 0, result.stderr + result.stdout

