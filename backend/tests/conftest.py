"""Shared pytest fixtures: isolated SQLite database, settings and factories."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings, reload_settings
from app.core.security import hash_password
from app.db.models import Base, Job, JobSource, Source, TelegramMessage, User, UserSettings
from app.db.session import create_engine_for_url, reset_engine

TEST_JWT_SECRET = "unit-test-secret-0123456789abcdef0123456789abcdef"
TEST_ENCRYPTION_KEY = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
TEST_PASSWORD = "TestPass123!"


def configure_test_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, database_url: str | None = None) -> None:
    """Point settings at isolated paths through environment variables."""
    url = database_url or f"sqlite+aiosqlite:///{(tmp_path / 'test.db').as_posix()}"
    values = {
        "APP_ENV": "test",
        "DATABASE_URL": url,
        "DATABASE_URL_SYNC": "",
        "DATA_DIR": str(tmp_path / "data"),
        "TELEGRAM_SESSION_DIR": str(tmp_path / "data" / "telegram"),
        "TELEGRAM_CREDENTIALS_FILE": str(tmp_path / "data" / "secrets" / "telegram.json"),
        "JWT_SECRET": TEST_JWT_SECRET,
        "APP_ENCRYPTION_KEY": TEST_ENCRYPTION_KEY,
        "REDIS_URL": "",
        "TELEGRAM_API_ID": "",
        "TELEGRAM_API_HASH": "",
        "DISCOVERY_CATALOG_URLS": "",
        "ADMIN_PASSWORD": "",
        "SMTP_HOST": "",
        "SMTP_USERNAME": "",
        "SMTP_PASSWORD": "",
        "SMTP_FROM": "",
        "LOGIN_ORIGIN": "",
        "GOOGLE_CLIENT_ID": "",
        "GOOGLE_CLIENT_SECRET": "",
        "TELEGRAM_LOGIN_CLIENT_ID": "",
        "TELEGRAM_LOGIN_CLIENT_SECRET": "",
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    reload_settings()


@pytest_asyncio.fixture
async def db_engine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[AsyncEngine]:
    configure_test_env(tmp_path, monkeypatch)
    await reset_engine()
    engine = create_engine_for_url(reload_settings().resolved_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()
    await reset_engine()


@pytest_asyncio.fixture
async def session_factory(db_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(db_engine, expire_on_commit=False, autoflush=False)


@pytest_asyncio.fixture
async def db_session(session_factory: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
    async with session_factory() as session:
        yield session


@pytest_asyncio.fixture
async def user(db_session: AsyncSession) -> User:
    account = User(
        email="owner@example.local",
        username="owner",
        password_hash=hash_password(TEST_PASSWORD),
        role="admin",
    )
    db_session.add(account)
    await db_session.flush()
    db_session.add(UserSettings(user_id=account.id, timezone="Asia/Krasnoyarsk"))
    await db_session.commit()
    return account


async def create_source(
    session: AsyncSession,
    user_id: int,
    username: str = "python_jobs",
    *,
    status: str = "active",
    telegram_chat_id: int | None = None,
) -> Source:
    source = Source(
        user_id=user_id,
        username=username.lower().lstrip("@"),
        title=f"@{username}",
        source_type="channel",
        link=f"https://t.me/{username}",
        status=status,
        telegram_chat_id=telegram_chat_id or abs(hash(username)) % 10_000_000_000,
    )
    session.add(source)
    await session.flush()
    return source


async def create_message(
    session: AsyncSession,
    source: Source,
    *,
    telegram_message_id: int = 100,
    text: str = "Python developer remote, $2000",
    published_at: datetime | None = None,
    is_processed: bool = False,
) -> TelegramMessage:
    message = TelegramMessage(
        source_id=source.id,
        telegram_chat_id=source.telegram_chat_id or 1,
        telegram_message_id=telegram_message_id,
        text=text,
        published_at=published_at or datetime.now(UTC),
        message_url=f"https://t.me/{source.username}/{telegram_message_id}",
        is_processed=is_processed,
    )
    session.add(message)
    await session.flush()
    return message


async def create_job(
    session: AsyncSession,
    user_id: int,
    source: Source | None = None,
    *,
    title: str = "Python Developer",
    published_at: datetime | None = None,
    salary_min: float | None = 2000,
    salary_max: float | None = 3000,
    salary_currency: str | None = "USD",
    profession: str | None = "developer",
    work_format: str | None = "remote",
    location: str | None = "Remote",
    status: str = "new",
    extra: dict[str, Any] | None = None,
) -> Job:
    now = datetime.now(UTC)
    message: TelegramMessage | None = None
    if source is not None:
        message = await create_message(session, source, telegram_message_id=int(now.timestamp() * 1000) % 1_000_000 + 1, is_processed=True)
    job = Job(
        user_id=user_id,
        source_id=source.id if source else None,
        primary_message_id=message.id if message else None,
        title=title,
        description="We are hiring a Python developer.",
        salary_min=salary_min,
        salary_max=salary_max,
        salary_currency=salary_currency,
        salary_raw="$2000-3000",
        profession=profession,
        work_format=work_format,
        location=location,
        published_at=published_at or now - timedelta(hours=1),
        discovered_at=now,
        status=status,
        relevance_score=0.9,
        **(extra or {}),
    )
    session.add(job)
    await session.flush()
    if message is not None and source is not None:
        session.add(
            JobSource(
                job_id=job.id,
                message_id=message.id,
                source_id=source.id,
                telegram_chat_id=message.telegram_chat_id,
                telegram_message_id=message.telegram_message_id,
                source_username=source.username,
                source_title=source.title,
                message_url=message.message_url,
                published_at=message.published_at,
                original_text=message.text,
                is_primary=True,
                similarity=1.0,
            )
        )
        await session.flush()
    return job


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"

@pytest.fixture
def sample_settings() -> Settings:
    return reload_settings()


async def register_verified(client, email: str, username: str) -> dict:
    """Capture outgoing test mail at the SMTP boundary. No production shortcuts."""
    from unittest.mock import patch

    from app.core.config import get_settings

    with patch.object(get_settings(), "smtp_host", "smtp.example.com"), \
            patch.object(get_settings(), "smtp_from", "jobflow@example.com"), \
            patch("app.services.registration.send_code") as mail:
        response = await client.post("/api/auth/register", json={
            "email": email, "password": TEST_PASSWORD, "username": username,
        })
        assert response.status_code == 202, response.text
        challenge = response.json()
        assert "access_token" not in challenge and "code" not in challenge
        recipient, code = mail.call_args.args
        assert recipient == email
        result = await client.post("/api/auth/register/verify", json={
            "challenge_id": challenge["challenge_id"], "code": code,
        })
        assert result.status_code == 200, result.text
        assert result.json()["user"]["approval_status"] == "approved"
        return result.json()
