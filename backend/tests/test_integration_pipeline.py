"""End-to-end integration test: Alembic migration -> API -> keyword rules -> real Parser/Dedup -> real Collector."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio
from alembic.config import Config
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from alembic import command
from app.api.deps import api_limiter, auth_limiter, discovery_limiter
from app.core.config import get_settings, reload_settings
from app.core.logging import redact_secrets
from app.db.models import Job, JobSource, ParserLog, TelegramMessage, User
from app.db.session import create_engine_for_url, get_session, reset_engine
from app.engines.parser.pipeline import MessageProcessor
from app.engines.telegram.collector import Collector
from app.engines.telegram.gateway import TelegramGateway
from app.main import create_app
from tests.conftest import TEST_PASSWORD, configure_test_env


class FakeEntity:
    def __init__(self, entity_id: int, title: str, username: str) -> None:
        self.id = entity_id
        self.title = title
        self.username = username
        self.broadcast = True


class FakeGateway(TelegramGateway):
    """In-memory gateway implementing the TelegramGateway contract for the real Collector."""

    def __init__(self, history: list[dict[str, Any]], entities: dict[str, Any]) -> None:
        self.api_id = 123456
        self.api_hash = "hash"
        self.session_file = Path("unit.session")
        self.connected = False
        self.history = history
        self.entities = entities
        self.handlers: list[Any] = []
        self.iter_calls: list[dict[str, Any]] = []
        self.me = type("Me", (), {"id": 777, "username": "collector_bot_user"})()

    async def connect(self) -> None:
        self.connected = True

    def is_connected(self) -> bool:
        return self.connected

    async def disconnect(self) -> None:
        self.connected = False

    async def get_me(self) -> Any:
        return self.me

    async def get_entity(self, entity: str) -> Any:
        key = entity.lstrip("@") if isinstance(entity, str) else entity
        if key not in self.entities:
            raise RuntimeError(f"entity {entity} not found")
        return self.entities[key]

    def iter_messages(self, chat: Any, *, limit: int | None = None, offset_date: datetime | None = None, min_id: int = 0):
        self.iter_calls.append({"chat": chat, "limit": limit, "offset_date": offset_date, "min_id": min_id})

        async def _iterator() -> AsyncIterator[dict[str, Any]]:
            for raw in self.history:
                if getattr(raw, "chat_id", None) is not None and raw.chat_id != chat.id:
                    continue
                if offset_date is not None and getattr(raw, "date", None) is not None and raw.date < offset_date:
                    continue
                raw_id = raw.get("id") if isinstance(raw, dict) else getattr(raw, "id", 0)
                if min_id and raw_id <= min_id:
                    continue
                yield raw

        return _iterator()

    async def send_code_request(self, phone: str) -> str:
        return "integration-code-hash"

    async def sign_in(self, phone=None, code=None, *, password=None, phone_code_hash=None):
        return self.me

    def add_event_handler(self, callback: Any) -> Any:
        self.handlers.append(callback)
        return callback

    def remove_event_handler(self, callback: Any) -> None:
        if callback in self.handlers:
            self.handlers.remove(callback)


class FakeTelegramMessage:
    def __init__(self, message_id: int, text: str, date: datetime, chat_id: int) -> None:
        self.id = message_id
        self.text = text
        self.date = date
        self.chat_id = chat_id
        self.chat = None
        self.media = None


@pytest_asyncio.fixture
async def integration_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[dict[str, Any]]:
    configure_test_env(tmp_path, monkeypatch)
    for key, value in (
        ("RATE_LIMIT_AUTH_PER_MINUTE", "1000"),
        ("RATE_LIMIT_API_PER_MINUTE", "1000"),
        ("RATE_LIMIT_DISCOVERY_PER_MINUTE", "1000"),
    ):
        monkeypatch.setenv(key, value)
    reload_settings()
    auth_limiter.reset()
    api_limiter.reset()
    discovery_limiter.reset()
    await reset_engine()
    settings = get_settings()

    # Apply the project's real Alembic migration to the isolated test database.
    alembic_ini = Path(__file__).resolve().parents[1] / "alembic.ini"
    alembic_dir = Path(__file__).resolve().parents[1] / "alembic"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("script_location", str(alembic_dir))
    cfg.set_main_option("sqlalchemy.url", settings.resolved_database_url)
    command.upgrade(cfg, "head")

    engine = create_engine_for_url(settings.resolved_database_url)
    session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    app = create_app()

    async def override_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_session] = override_session
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield {"client": client, "session_factory": session_factory, "settings": settings}
    await engine.dispose()
    await reset_engine()


async def register_and_headers(
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    email: str = "flow@example.com",
) -> dict[str, str]:
    registered = await client.post(
        "/api/auth/register", json={"email": email, "password": TEST_PASSWORD, "username": "flow"}
    )
    assert registered.status_code == 201, registered.text
    body = registered.json()
    assert body["approval_status"] == "pending"
    async with session_factory() as session:
        account = await session.get(User, body["user"]["id"])
        assert account is not None
        account.approval_status = "approved"
        account.role = "admin"
        await session.commit()
    logged = await client.post("/api/auth/login", json={"email": email, "password": TEST_PASSWORD})
    assert logged.status_code == 200, logged.text
    return {"Authorization": f"Bearer {logged.json()['access_token']}"}


async def test_collector_parser_dedup_keywords_and_api_e2e(integration_env: dict[str, Any]) -> None:
    client: httpx.AsyncClient = integration_env["client"]
    session_factory: async_sessionmaker[AsyncSession] = integration_env["session_factory"]
    settings = integration_env["settings"]
    headers = await register_and_headers(client, session_factory)

    # Keyword group with positive, synonym and negative rules created through the API.
    group_resp = await client.post(
        "/api/keyword-groups",
        headers=headers,
        json={"name": "Python Development", "match_mode": "any", "priority": 10},
    )
    assert group_resp.status_code == 201, group_resp.text
    group_id = group_resp.json()["id"]
    for value, kind in (("Python", "positive"), ("FastAPI", "synonym"), ("Курсы Python", "negative")):
        created = await client.post(
            "/api/keywords", headers=headers, json={"value": value, "kind": kind, "group_id": group_id}
        )
        assert created.status_code == 201, created.text

    # Two Telegram sources: one via Sources API, one via Discovery approve.
    first = await client.post(
        "/api/sources", headers=headers, json={"username": "@python_jobs", "title": "Python Jobs", "initial_import_days": 7}
    )
    assert first.status_code == 201, first.text
    first_source = first.json()
    second = await client.post("/api/sources", headers=headers, json={"username": "backend_remote", "initial_import_days": 7})
    assert second.status_code == 201, second.text

    # Newly added sources start as pending and must be resumed before the collector picks them up.
    for created in (first_source, second.json()):
        assert created["status"] == "pending"
        resumed = await client.post(f"/api/sources/{created['id']}/resume", headers=headers)
        assert resumed.status_code == 200, resumed.text
        assert resumed.json()["status"] == "active"

    # Discovery: query -> run -> approve existing candidate -> 409 duplicate approval.
    query_resp = await client.post("/api/discovery/queries", headers=headers, json={"query": "Работа Python"})
    assert query_resp.status_code == 201, query_resp.text
    async with session_factory() as session:
        from app.db.models import SourceCandidate

        candidate = SourceCandidate(
            user_id=1, username="probe_community", title="Probe Community", status="new", origin="catalog"
        )
        session.add(candidate)
        await session.commit()
        candidate_id = candidate.id
    approved = await client.post(f"/api/discovery/candidates/{candidate_id}/approve", headers=headers)
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "added"
    again = await client.post(f"/api/discovery/candidates/{candidate_id}/approve", headers=headers)
    assert again.status_code == 409
    sources_list = (await client.get("/api/sources", headers=headers)).json()
    assert any(item["username"] == "probe_community" and item["status"] == "active" for item in sources_list["items"])

    # Collector imports recent history, filters by keys, parses and deduplicates two publications.
    now = datetime.now(UTC)
    text = "Ищем Python разработчика. FastAPI, удалённо. Зарплата от 150 000 рублей в месяц."
    gateway = FakeGateway(
        history=[
            FakeTelegramMessage(101, text, now - timedelta(hours=2), -1001),
            FakeTelegramMessage(102, "Курсы Python для начинающих — бесплатный вебинар!", now - timedelta(hours=1), -1001),
            FakeTelegramMessage(103, text, now - timedelta(minutes=20), -1002),
        ],
        entities={
            "python_jobs": FakeEntity(-1001, "Python Jobs", "python_jobs"),
            "backend_remote": FakeEntity(-1002, "Backend Remote", "backend_remote"),
            -1001: FakeEntity(-1001, "Python Jobs", "python_jobs"),
            -1002: FakeEntity(-1002, "Backend Remote", "backend_remote"),
        },
    )
    collector = Collector(
        gateway,
        session_factory,
        processor=MessageProcessor(),
        settings=settings,
        worker_mode="test",
        instance_id="integration",
        idle_interval=0.01,
    )
    ready = asyncio.Event()
    collector._on_connected = ready.set
    task = asyncio.create_task(collector.run(acquire_lock=False))
    await asyncio.wait_for(ready.wait(), timeout=8)
    await asyncio.sleep(0.2)

    # Live message: excluded by the negative rule even though it mentions Python.
    gateway.history = []
    gateway.handlers[0]({"id": 104, "message": {"id": 104, "text": "Курсы Python — записывайтесь!", "date": now, "chat_id": -1001}})
    await asyncio.sleep(0.25)
    # Live duplicate from another chat should merge into the same job with a second publication.
    gateway.handlers[0]({"id": 105, "message": {"id": 105, "text": text, "date": now, "chat_id": -1002}})
    await asyncio.sleep(0.25)
    collector.request_stop()
    await asyncio.wait_for(task, timeout=8)
    assert not gateway.is_connected()

    async with session_factory() as session:
        jobs = (await session.execute(select(Job))).scalars().all()
        assert len(jobs) == 1, [(j.id, j.title) for j in jobs]
        job = jobs[0]
        assert job.profession in {"developer", "backend"}
        assert job.salary_currency == "RUB" and job.salary_axis_usd and job.salary_axis_usd > 0
        assert job.work_format in {"remote", "office", "hybrid", "unknown"}
        assert job.is_favorite is False
        publications = (await session.execute(select(JobSource).where(JobSource.job_id == job.id))).scalars().all()
        assert len(publications) == 3  # 101 from python_jobs, 103 and 105 from backend_remote
        assert sum(1 for p in publications if p.is_primary) == 1
        messages = (await session.execute(select(TelegramMessage).order_by(TelegramMessage.telegram_message_id))).scalars().all()
        assert [(m.telegram_message_id, m.is_processed, m.is_matched) for m in messages] == [
            (101, True, True),
            (102, True, False),
            (103, True, True),
            (104, True, False),
            (105, True, True),
        ]
        logs = (await session.execute(select(ParserLog))).scalars().all()
        assert logs, "ParserLog entries expected"
        job_id = job.id

    # API returns the parsed job with all publications and supports filters/sorting/favorites/analytics.
    listing = await client.get("/api/jobs?q=python&only_new=true&currency=RUB&sort=salary_axis_usd&order=desc", headers=headers)
    assert listing.status_code == 200, listing.text
    body = listing.json()
    assert body["total"] == 1 and body["items"][0]["id"] == job_id
    assert body["items"][0]["source_usernames"] == ["python_jobs", "backend_remote"]
    detail = await client.get(f"/api/jobs/{job_id}", headers=headers)
    assert detail.status_code == 200
    assert len(detail.json()["publications"]) == 3
    assert detail.json()["original_url"].startswith("https://t.me/")
    fav = await client.post(f"/api/jobs/{job_id}/favorite", headers=headers)
    assert fav.status_code == 200 and fav.json()["is_favorite"] is True
    fav_list = await client.get("/api/jobs?only_favorites=true", headers=headers)
    assert fav_list.json()["total"] == 1

    analytics = (await client.get("/api/statistics?days=7", headers=headers)).json()
    assert analytics["total_jobs"] == 1
    assert analytics["duplicates_count"] == 2
    assert analytics["publications_total"] == 3
    assert sum(day["count"] for day in analytics["jobs_by_day"]) == 1
    dashboard = (await client.get("/api/statistics/dashboard?days=7", headers=headers)).json()
    # The single Job absorbed two duplicate publications, so no Job remains without duplicates.
    assert dashboard["total_jobs"] == 1 and dashboard["unique_jobs_count"] == 0
    assert dashboard["duplicates_count"] == 2 and dashboard["publications_total"] == 3

    # Keywords test endpoint mirrors parser matcher.
    tested = await client.post("/api/keywords/test", headers=headers, json={"text": "Нужен Python разработчик, FastAPI", "group_id": group_id})
    assert tested.json()["matched"] is True
    rejected = await client.post("/api/keywords/test", headers=headers, json={"text": "Курсы Python бесплатно"})
    assert rejected.json()["matched"] is False and rejected.json()["excluded"] is True

    # Source messages/stats endpoints and bulk delete.
    messages_resp = await client.get(f"/api/sources/{first_source['id']}/messages", headers=headers)
    assert messages_resp.status_code == 200 and len(messages_resp.json()) >= 2
    stats_resp = await client.get(f"/api/sources/{first_source['id']}/stats", headers=headers)
    assert stats_resp.status_code == 200 and stats_resp.json()["messages_processed"] >= 1
    deleted = await client.post("/api/jobs/bulk-delete", headers=headers, json={"ids": [job_id]})
    assert deleted.json()["deleted"] == 1
    assert (await client.get("/api/jobs", headers=headers)).json()["total"] == 0


async def test_reprocessing_same_message_is_idempotent(integration_env: dict[str, Any]) -> None:
    client: httpx.AsyncClient = integration_env["client"]
    session_factory: async_sessionmaker[AsyncSession] = integration_env["session_factory"]
    headers = await register_and_headers(client, session_factory, "idem@example.com")
    source = (await client.post("/api/sources", headers=headers, json={"username": "python_jobs"})).json()

    async with session_factory() as session:
        message = TelegramMessage(
            source_id=source["id"],
            telegram_chat_id=-1001,
            telegram_message_id=55,
            text="Backend Developer (Python), Django, FastAPI. Офис в Москве. Зарплата 250 000 ₽.",
            published_at=datetime.now(UTC) - timedelta(minutes=5),
            message_url="https://t.me/python_jobs/55",
        )
        session.add(message)
        await session.commit()
        first = await MessageProcessor().process(session, message)
        second = await MessageProcessor().process(session, message)

    assert first is not None and second is not None
    assert first.created is True
    # Reprocessing is idempotent: skipped as already processed, no new job or publication.
    assert second.reason == "already_processed" and second.matched is True
    assert second.created is False and second.merged is False
    assert second.job_id == first.job_id
    async with session_factory() as session:
        assert len((await session.execute(select(Job))).scalars().all()) == 1
        assert len((await session.execute(select(JobSource))).scalars().all()) == 1
        assert len((await session.execute(select(TelegramMessage))).scalars().all()) == 1


def test_encryption_key_and_log_redaction() -> None:
    key = Fernet.generate_key()
    assert len(key) > 32
    assert get_settings() is not None
    masked = redact_secrets("token=secret123 password=hunter2 api_hash=abcdef")
    assert "secret123" not in masked and "hunter2" not in masked and "abcdef" not in masked


def test_secret_filter_preserves_structured_log_args() -> None:
    import logging

    from app.core.logging import SecretFilter

    secret_filter = SecretFilter()
    access = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:5000", "POST", "/api/auth/login", "1.1", 200),
        None,
    )
    assert secret_filter.filter(access) is True
    # uvicorn's AccessFormatter unpacks record.args as a 5-tuple; it must keep its shape.
    client_addr, method, full_path, http_version, status_code = access.args
    assert (client_addr, method, full_path, http_version, status_code) == (
        "127.0.0.1:5000",
        "POST",
        "/api/auth/login",
        "1.1",
        200,
    )
    assert access.getMessage().endswith('" 200')

    leaky = logging.LogRecord(
        "app.test", logging.INFO, __file__, 1, "login token=%s ok", ("secret-token-value",), None
    )
    assert secret_filter.filter(leaky) is True
    assert "secret-token-value" not in leaky.getMessage()

    templated = logging.LogRecord(
        "app.test", logging.INFO, __file__, 1, "token=%s ok", ("secret-token-value",), None
    )
    assert secret_filter.filter(templated) is True
    assert "secret-token-value" not in templated.getMessage()

