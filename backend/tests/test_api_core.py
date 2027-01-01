"""API integration tests using httpx ASGITransport and isolated SQLite."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api.deps import api_limiter, auth_limiter, discovery_limiter
from app.db.models import Base, CollectorState, KeywordGroup, ParserLog, Source, TelegramCredential, User
from app.db.session import create_engine_for_url, get_session, reset_engine
from app.engines.contracts import (
    AuthStep,
    DiscoveredCandidate,
    GroupMatch,
    KeywordMatchResult,
    ProcessOutcome,
)
from app.main import create_app
from tests.conftest import (
    TEST_PASSWORD,
    configure_test_env,
    create_job,
    create_message,
    create_source,
    register_verified,
)


async def test_queue_status_and_manual_retry(api_env):
    client, factory = api_env["client"], api_env["session_factory"]
    tokens = await register(client, factory)
    headers = auth_headers(tokens)
    async with factory() as session:
        source = await create_source(session, tokens["user"]["id"])
        waiting = await create_message(session, source)
        waiting.created_at = datetime.now(UTC) - timedelta(seconds=60)
        failed = await create_message(session, source, telegram_message_id=101)
        failed.attempts = 5
        failed.error = "TimeoutError"
        await create_message(session, source, telegram_message_id=102, is_processed=True)
        await session.commit()
    status = (await client.get("/api/parser/status", headers=headers)).json()
    assert status["queue"]["pending"] == status["collector"]["queue_size"] == 1
    assert status["queue"]["failed"] == 1 and status["queue"]["lag_seconds"] >= 60
    for count in (1, 0):
        assert (await client.post("/api/parser/retry", headers=headers)).json() == {"retried": count}
    queue = (await client.get("/api/parser/status", headers=headers)).json()["queue"]
    assert queue["pending"] == 2 and queue["failed"] == 0


@pytest_asyncio.fixture
async def api_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[dict]:
    configure_test_env(tmp_path, monkeypatch)
    from app.core.config import reload_settings

    for env_key, env_value in (
        ("RATE_LIMIT_AUTH_PER_MINUTE", "1000"),
        ("RATE_LIMIT_API_PER_MINUTE", "1000"),
        ("RATE_LIMIT_DISCOVERY_PER_MINUTE", "1000"),
    ):
        monkeypatch.setenv(env_key, env_value)
    reload_settings()
    auth_limiter.reset()
    api_limiter.reset()
    discovery_limiter.reset()
    await reset_engine()
    engine: AsyncEngine = create_engine_for_url(configured_url(tmp_path))
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
        engine, expire_on_commit=False, autoflush=False
    )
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
        yield {"app": app, "client": client, "session_factory": session_factory, "engine": engine}
    await engine.dispose()
    await reset_engine()


def configured_url(tmp_path: Path) -> str:
    from app.core.config import get_settings

    return get_settings().resolved_database_url


async def register(
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    email: str = "tester@example.com",
    *,
    role: str = "admin",
) -> dict:
    registered = await register_verified(client, email, "tester")
    async with session_factory() as session:
        account = await session.get(User, registered["user"]["id"])
        assert account is not None
        account.approval_status = "approved"
        account.role = role
        await session.commit()
    logged = await client.post(
        "/api/auth/login", json={"email": email, "password": TEST_PASSWORD}
    )
    assert logged.status_code == 200, logged.text
    return logged.json()


def auth_headers(tokens: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


async def test_health_and_auth_flow(api_env: dict, monkeypatch) -> None:
    from app.services import registration

    monkeypatch.setattr(registration, "mail_enabled", lambda: True)
    client: httpx.AsyncClient = api_env["client"]
    health = await client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    tokens = await register(client, api_env["session_factory"])
    assert tokens["token_type"] == "bearer"
    assert tokens["user"]["email"] == "tester@example.com"
    headers = auth_headers(tokens)

    me = await client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["settings"]["timezone"] == "UTC"

    duplicate = await client.post(
        "/api/auth/register", json={"email": "tester@example.com", "password": TEST_PASSWORD}
    )
    assert duplicate.status_code == 409

    wrong = await client.post(
        "/api/auth/login", json={"email": "tester@example.com", "password": "wrong-pass-1"}
    )
    assert wrong.status_code == 401

    login = await client.post(
        "/api/auth/login", json={"email": "tester@example.com", "password": TEST_PASSWORD}
    )
    assert login.status_code == 200
    refreshed = await client.post("/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refreshed.status_code == 200
    assert refreshed.json()["access_token"]

    assert (await client.get("/api/jobs")).status_code == 401
    assert (await client.get("/api/jobs", headers={"Authorization": "Bearer broken"})).status_code == 401

    patched = await client.patch(
        "/api/auth/me",
        headers=headers,
        json={"username": "renamed", "settings": {"timezone": "Asia/Krasnoyarsk", "jobs_page_size": 25}},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["username"] == "renamed"
    assert patched.json()["settings"]["timezone"] == "Asia/Krasnoyarsk"
    settings = await client.patch("/api/settings", headers=headers, json={"theme": "dark"})
    assert settings.status_code == 200
    assert settings.json()["theme"] == "dark"


async def test_jobs_filtering_sorting_pagination_and_crud(api_env: dict) -> None:
    client: httpx.AsyncClient = api_env["client"]
    session_factory = api_env["session_factory"]
    tokens = await register(client, session_factory)
    headers = auth_headers(tokens)
    user_id = tokens["user"]["id"]

    async with session_factory() as session:
        source = await create_source(session, user_id, "python_jobs")
        now = datetime.now(UTC)
        job_old = await create_job(
            session, user_id, source, title="Junior Python Developer", salary_min=800, salary_max=1200,
            published_at=now - timedelta(days=5), extra={"salary_axis_usd": 1000},
        )
        job_new = await create_job(
            session, user_id, source, title="Senior FastAPI Engineer", salary_min=4000, salary_max=6000,
            published_at=now - timedelta(hours=2), extra={"salary_axis_usd": 5000, "matched_keywords": ["FastAPI"]},
        )
        job_design = await create_job(
            session, user_id, source, title="UI/UX Designer", profession="designer", work_format="office",
            salary_min=150000, salary_max=200000, salary_currency="RUB", published_at=now - timedelta(days=1),
            extra={"salary_axis_usd": 2200, "matched_keywords": ["designer"]},
        )
        deleted = await create_job(session, user_id, source, title="Deleted job", published_at=now)
        deleted.deleted_at = now
        await session.commit()
        old_id, new_id, design_id = job_old.id, job_new.id, job_design.id

    listing = await client.get("/api/jobs", headers=headers, params={"page_size": 2, "page": 1})
    assert listing.status_code == 200
    payload = listing.json()
    assert payload["total"] == 3
    assert payload["pages"] == 2
    assert [item["id"] for item in payload["items"]] == [new_id, design_id]
    first_item = payload["items"][0]
    assert first_item["source_usernames"] == ["python_jobs"]
    assert first_item["publications_count"] == 1
    assert first_item["original_url"].startswith("https://t.me/python_jobs/")

    page_two = await client.get("/api/jobs", headers=headers, params={"page_size": 2, "page": 2})
    assert [item["id"] for item in page_two.json()["items"]] == [old_id]

    by_salary = await client.get("/api/jobs", headers=headers, params={"sort": "salary_axis_usd", "order": "asc"})
    assert [item["id"] for item in by_salary.json()["items"]] == [old_id, design_id, new_id]

    by_salary_desc = await client.get(
        "/api/jobs", headers=headers, params={"sort": "salary_axis_usd", "order": "desc"}
    )
    assert [item["id"] for item in by_salary_desc.json()["items"]] == [new_id, design_id, old_id]

    search = await client.get("/api/jobs", headers=headers, params={"q": "fastapi"})
    assert [item["id"] for item in search.json()["items"]] == [new_id]

    filtered = await client.get(
        "/api/jobs", headers=headers,
        params={"work_format": "office", "profession": "designer", "currency": "RUB", "salary_min": 100000},
    )
    assert [item["id"] for item in filtered.json()["items"]] == [design_id]

    by_keyword = await client.get("/api/jobs", headers=headers, params={"keyword": "FastAPI"})
    assert [item["id"] for item in by_keyword.json()["items"]] == [new_id]

    date_filtered = await client.get(
        "/api/jobs", headers=headers,
        params={
            "date_from": (datetime.now(UTC) - timedelta(days=2)).date().isoformat(),
            "date_to": datetime.now(UTC).date().isoformat(),
        },
    )
    assert {item["id"] for item in date_filtered.json()["items"]} == {new_id, design_id}

    no_match = await client.get("/api/jobs", headers=headers, params={"q": "nonexistent-xyz"})
    assert no_match.json()["total"] == 0
    bad_date = await client.get("/api/jobs", headers=headers, params={"date_from": "not-a-date"})
    assert bad_date.status_code == 422

    detail = await client.get(f"/api/jobs/{new_id}", headers=headers)
    assert detail.status_code == 200
    assert len(detail.json()["publications"]) == 1
    assert detail.json()["publications"][0]["is_primary"] is True

    favorite = await client.post(f"/api/jobs/{new_id}/favorite", headers=headers)
    assert favorite.status_code == 200 and favorite.json()["is_favorite"] is True
    favorites = await client.get("/api/jobs", headers=headers, params={"only_favorites": True})
    assert [item["id"] for item in favorites.json()["items"]] == [new_id]
    unfavorite = await client.delete(f"/api/jobs/{new_id}/favorite", headers=headers)
    assert unfavorite.json()["is_favorite"] is False

    patch_response = await client.patch(
        f"/api/jobs/{old_id}", headers=headers, json={"status": "relevant", "title": "Python Developer"}
    )
    assert patch_response.status_code == 200
    assert patch_response.json()["status"] == "relevant"
    invalid_patch = await client.patch(f"/api/jobs/{old_id}", headers=headers, json={"status": "bogus"})
    assert invalid_patch.status_code == 422

    bulk = await client.post("/api/jobs/bulk-delete", headers=headers, json={"ids": [old_id, design_id]})
    assert bulk.status_code == 200
    assert bulk.json()["deleted"] == 2
    remaining = await client.get("/api/jobs", headers=headers)
    assert [item["id"] for item in remaining.json()["items"]] == [new_id]

    deleted_single = await client.delete(f"/api/jobs/{new_id}", headers=headers)
    assert deleted_single.status_code == 200
    assert (await client.get(f"/api/jobs/{new_id}", headers=headers)).status_code == 404
    assert (await client.get("/api/jobs", headers=headers)).json()["total"] == 0

    csv_export = await client.get("/api/jobs/export", headers=headers)
    assert csv_export.status_code == 200
    assert "text/csv" in csv_export.headers["content-type"]


async def test_user_isolation_between_accounts(api_env: dict) -> None:
    client: httpx.AsyncClient = api_env["client"]
    session_factory = api_env["session_factory"]
    first = await register(client, session_factory, "first@example.com", role="user")
    second = await register(client, session_factory, "second@example.com", role="user")
    async with session_factory() as session:
        job = await create_job(session, first["user"]["id"], title="Private vacancy")
        await session.commit()
        job_id = job.id
    response = await client.get(f"/api/jobs/{job_id}", headers=auth_headers(second))
    assert response.status_code == 404
    listing = await client.get("/api/jobs", headers=auth_headers(second))
    assert listing.json()["total"] == 0
    assert (await client.delete(f"/api/jobs/{job_id}", headers=auth_headers(second))).status_code == 403


async def test_sources_crud_and_duplicates(api_env: dict) -> None:
    client: httpx.AsyncClient = api_env["client"]
    session_factory = api_env["session_factory"]
    tokens = await register(client, session_factory)
    headers = auth_headers(tokens)
    user_id = tokens["user"]["id"]

    bad = await client.post("/api/sources", headers=headers, json={"username": "ab"})
    assert bad.status_code == 422
    reserved = await client.post("/api/sources", headers=headers, json={"link": "https://t.me/joinchat"})
    assert reserved.status_code == 422

    created = await client.post("/api/sources", headers=headers, json={"link": "https://t.me/Python_Jobs"})
    assert created.status_code == 201, created.text
    source = created.json()
    assert source["username"] == "python_jobs"
    assert source["status"] == "pending"
    source_id = source["id"]

    duplicate = await client.post("/api/sources", headers=headers, json={"username": "@python_jobs"})
    assert duplicate.status_code == 409

    listing = await client.get("/api/sources", headers=headers)
    assert listing.json()["total"] == 1

    paused = await client.post(f"/api/sources/{source_id}/pause", headers=headers)
    assert paused.json()["status"] == "paused"
    resumed = await client.post(f"/api/sources/{source_id}/resume", headers=headers)
    assert resumed.json()["status"] == "active"

    patched = await client.patch(
        f"/api/sources/{source_id}", headers=headers, json={"title": "Python Jobs", "initial_import_days": 3}
    )
    assert patched.json()["title"] == "Python Jobs"
    assert patched.json()["initial_import_days"] == 3

    checked = await client.post(f"/api/sources/{source_id}/check", headers=headers)
    assert checked.status_code == 200
    assert checked.json()["checked_at"] is not None

    async with session_factory() as session:
        source_row = await session.get(Source, source_id)
        job = await create_job(session, user_id, source_row, title="Job from source")
        await create_job(session, user_id, source_row, title="Another job")
        await session.commit()
        assert job.source_id == source_id

    messages = await client.get(f"/api/sources/{source_id}/messages", headers=headers, params={"limit": 5})
    assert messages.status_code == 200
    assert len(messages.json()) == 2
    stats = await client.get(f"/api/sources/{source_id}/stats", headers=headers)
    assert stats.status_code == 200
    assert stats.json()["jobs_count"] == 2

    deleted = await client.delete(f"/api/sources/{source_id}", headers=headers)
    assert deleted.status_code == 200
    assert (await client.get(f"/api/sources/{source_id}", headers=headers)).status_code == 404
    assert (await client.get("/api/sources", headers=headers)).json()["total"] == 0
    again = await client.post("/api/sources", headers=headers, json={"username": "python_jobs"})
    assert again.status_code == 409


async def test_keywords_groups_and_rule_testing(api_env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    client: httpx.AsyncClient = api_env["client"]
    tokens = await register(client, api_env["session_factory"])
    headers = auth_headers(tokens)

    group = await client.post(
        "/api/keyword-groups", headers=headers,
        json={"name": "Python Development", "match_mode": "any", "priority": 10},
    )
    assert group.status_code == 201, group.text
    group_id = group.json()["id"]
    dup_group = await client.post("/api/keyword-groups", headers=headers, json={"name": "Python Development"})
    assert dup_group.status_code == 409

    first = await client.post(
        "/api/keywords", headers=headers,
        json={"value": "Python", "kind": "positive", "group_id": group_id, "synonyms": ["питон", "питон "]},
    )
    assert first.status_code == 201, first.text
    assert first.json()["synonyms"] == ["питон"]
    second = await client.post(
        "/api/keywords", headers=headers,
        json={"value": "Курсы Python", "kind": "negative", "group_id": group_id},
    )
    assert second.status_code == 201
    dup_keyword = await client.post(
        "/api/keywords", headers=headers,
        json={"value": "Python", "kind": "positive", "group_id": group_id},
    )
    assert dup_keyword.status_code == 409

    groups = await client.get("/api/keyword-groups", headers=headers)
    assert groups.status_code == 200
    assert len(groups.json()) == 1
    assert len(groups.json()[0]["keywords"]) == 2
    listing = await client.get("/api/keywords", headers=headers)
    assert len(listing.json()) == 1

    updated = await client.patch(
        f"/api/keywords/{first.json()['id']}", headers=headers, json={"weight": 2.0, "is_active": False},
    )
    assert updated.json()["weight"] == 2.0 and updated.json()["is_active"] is False

    async def fake_match_keywords_for_user(
        session: AsyncSession, user_id: int, text: str, *, group_id: int | None = None
    ) -> KeywordMatchResult:
        assert user_id == tokens["user"]["id"]
        if group_id is not None:
            stored_group = await session.get(KeywordGroup, group_id)
            assert stored_group is not None
        if "курсы python" in text.lower():
            return KeywordMatchResult(matched=False, excluded=True, excluded_terms=("Курсы Python",))
        if "python" in text.lower():
            return KeywordMatchResult(
                matched=True, relevance_score=0.75, matched_terms=("Python",),
                groups=(
                    GroupMatch(
                        group_id=group_id, group_name="Python Development", matched=True,
                        excluded=False, matched_terms=("Python",), score=0.75,
                    ),
                ),
            )
        return KeywordMatchResult(matched=False)

    from app.services import runtime as runtime_module

    monkeypatch.setattr(runtime_module, "match_keywords_for_user", fake_match_keywords_for_user)
    tested = await client.post(
        "/api/keywords/test", headers=headers, json={"text": "Ищем Python разработчика", "group_id": group_id}
    )
    assert tested.status_code == 200, tested.text
    assert tested.json()["matched"] is True
    assert tested.json()["matched_terms"] == ["Python"]
    assert tested.json()["groups"][0]["group_name"] == "Python Development"
    rejected = await client.post(
        "/api/keywords/test", headers=headers, json={"text": "Курсы Python бесплатно", "group_id": group_id}
    )
    assert rejected.json()["matched"] is False
    assert rejected.json()["excluded"] is True
    missing_group = await client.post(
        "/api/keywords/test", headers=headers, json={"text": "Python", "group_id": 9999}
    )
    assert missing_group.status_code == 404

    patched_group = await client.patch(
        f"/api/keyword-groups/{group_id}", headers=headers, json={"match_mode": "all", "whole_word": True}
    )
    assert patched_group.json()["match_mode"] == "all"
    assert patched_group.json()["whole_word"] is True
    removed = await client.delete(f"/api/keywords/{second.json()['id']}", headers=headers)
    assert removed.status_code == 200
    removed_group = await client.delete(f"/api/keyword-groups/{group_id}", headers=headers)
    assert removed_group.status_code == 200
    assert (await client.get("/api/keyword-groups", headers=headers)).json() == []


async def test_discovery_search_candidates_and_approval(api_env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    client: httpx.AsyncClient = api_env["client"]
    tokens = await register(client, api_env["session_factory"])
    headers = auth_headers(tokens)
    user_id = tokens["user"]["id"]

    bad_search = await client.post("/api/discovery/search", headers=headers, json={})
    assert bad_search.status_code == 422

    query = await client.post("/api/discovery/queries", headers=headers, json={"query": "Работа Python"})
    assert query.status_code == 201
    query_id = query.json()["id"]
    assert (await client.post("/api/discovery/queries", headers=headers, json={"query": "Работа Python"})).status_code == 409

    calls: list[tuple[str, int | None]] = []

    async def fake_run_discovery_search(query_text: str, *, limit: int | None = None) -> list[DiscoveredCandidate]:
        calls.append((query_text, limit))
        if query_text == "broken":
            raise RuntimeError("upstream failed")
        return [
            DiscoveredCandidate(
                username="Python_Jobs", title="Python Jobs", community_type="channel",
                description="Вакансии Python", inferred_topic="IT / разработка", origin="catalog_tgstat",
                origin_url="https://tgstat.ru/channel/@python_jobs", participants_count=12000,
            ),
            DiscoveredCandidate(username="ab", title="garbage"),
            DiscoveredCandidate(username="design_jobs", title="Design Jobs", community_type="group"),
        ]

    from app.services import runtime as runtime_module

    monkeypatch.setattr(runtime_module, "run_discovery_search", fake_run_discovery_search)

    search = await client.post("/api/discovery/search", headers=headers, json={"query_id": query_id, "limit": 25})
    assert search.status_code == 200, search.text
    body = search.json()
    assert body["discovered"] == 2 and body["updated"] == 0
    assert calls == [("Работа Python", 25)]
    assert [c["username"] for c in body["candidates"]] == ["python_jobs", "design_jobs"]
    assert body["candidates"][0]["link"] == "https://t.me/python_jobs"
    assert body["candidates"][0]["status"] == "new"

    repeat = await client.post("/api/discovery/search", headers=headers, json={"query": "Работа Python"})
    assert repeat.json()["discovered"] == 0 and repeat.json()["updated"] == 2
    assert (await client.get("/api/discovery", headers=headers)).json()["total"] == 2

    queries = await client.get("/api/discovery/queries", headers=headers)
    run_query = queries.json()[0]
    assert run_query["last_run_at"] is not None
    assert run_query["last_status"] == "success"
    failed = await client.post("/api/discovery/search", headers=headers, json={"query": "broken"})
    assert failed.status_code == 200
    assert failed.json()["status"] == "error" and failed.json()["error"]

    candidate_id = body["candidates"][0]["id"]
    rejected = await client.post(f"/api/discovery/candidates/{body['candidates'][1]['id']}/reject", headers=headers)
    assert rejected.json()["status"] == "rejected"
    approved = await client.post(f"/api/discovery/candidates/{candidate_id}/approve", headers=headers)
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "added"
    again = await client.post(f"/api/discovery/candidates/{candidate_id}/approve", headers=headers)
    assert again.status_code == 409
    sources = await client.get("/api/sources", headers=headers)
    assert sources.json()["total"] == 1
    assert sources.json()["items"][0]["username"] == "python_jobs"
    assert sources.json()["items"][0]["status"] == "active"

    only_new = await client.get("/api/discovery", headers=headers, params={"status": "new"})
    assert only_new.json()["total"] == 0
    deleted_query = await client.delete(f"/api/discovery/queries/{query_id}", headers=headers)
    assert deleted_query.status_code == 200
    async with api_env["session_factory"]() as session:
        assert (await session.get(User, user_id)) is not None


async def test_statistics_endpoints(api_env: dict) -> None:
    client: httpx.AsyncClient = api_env["client"]
    session_factory = api_env["session_factory"]
    tokens = await register(client, session_factory)
    headers = auth_headers(tokens)
    user_id = tokens["user"]["id"]
    async with session_factory() as session:
        source = await create_source(session, user_id, "stats_source", status="active")
        now = datetime.now(UTC)
        await create_job(session, user_id, source, title="Backend", published_at=now - timedelta(hours=1),
                         extra={"salary_axis_usd": 1500})
        second_job = await create_job(session, user_id, source, title="Frontend", published_at=now - timedelta(days=2),
                         extra={"salary_axis_usd": 4500})
        second_job.discovered_at = now - timedelta(days=2)
        await create_job(session, user_id, source, title="No salary", salary_min=None, salary_max=None,
                         salary_currency=None, published_at=now, extra={"salary_axis_usd": None})
        session.add(CollectorState(id=1, status="running"))
        await session.commit()

    stats = await client.get("/api/statistics", headers=headers, params={"days": 7})
    assert stats.status_code == 200, stats.text
    data = stats.json()
    assert data["total_jobs"] == 3
    assert data["new_jobs"] == 3
    assert data["jobs_today"] == 2
    assert data["sources_total"] == 1 and data["sources_active"] == 1
    assert data["active_parsers"] == 1
    assert len(data["jobs_by_day"]) == 7
    assert sum(item["count"] for item in data["jobs_by_day"]) == 3
    buckets = {item["bucket"]: item["count"] for item in data["salary_distribution"]}
    assert buckets["unknown"] == 1
    assert buckets["1000_2000"] == 1
    assert buckets["4000_plus"] == 1
    assert data["top_professions"][0]["count"] == 3
    assert data["source_activity"][0]["username"] == "stats_source"
    dashboard = await client.get("/api/statistics/dashboard", headers=headers)
    assert dashboard.status_code == 200


async def test_parser_control_and_telegram_endpoints(api_env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    client: httpx.AsyncClient = api_env["client"]
    session_factory = api_env["session_factory"]
    tokens = await register(client, session_factory)
    headers = auth_headers(tokens)
    user_id = tokens["user"]["id"]

    status_response = await client.get("/api/parser/status", headers=headers)
    assert status_response.status_code == 200, status_response.text
    status_body = status_response.json()
    assert status_body["collector"]["status"] == "stopped"
    assert status_body["backend"]["status"] == "ok"
    assert status_body["queue"]["enabled"] is False

    start_without_auth = await client.post("/api/parser/start", headers=headers)
    assert start_without_auth.status_code == 409

    async with session_factory() as session:
        session.add(TelegramCredential(id=1, user_id=user_id, is_authorized=True))
        await session.commit()

    enqueued_calls: list[str] = []

    async def fake_enqueue_job(function_name: str, *args, **kwargs) -> bool:
        enqueued_calls.append(function_name)
        return True

    events: list[tuple[str, dict]] = []

    async def fake_publish_event(event_type: str, data: dict) -> None:
        events.append((event_type, data))

    from app.services import runtime as runtime_module

    monkeypatch.setattr(runtime_module, "enqueue_job", fake_enqueue_job)
    monkeypatch.setattr(runtime_module, "publish_event", fake_publish_event)

    started = await client.post("/api/parser/start", headers=headers)
    assert started.status_code == 200, started.text
    assert started.json()["status"] == "starting"
    assert started.json()["enqueued"] is True
    assert enqueued_calls == ["run_collector"]

    stopped = await client.post("/api/parser/stop", headers=headers)
    assert stopped.json()["status"] == "stopping"
    logs = await client.get("/api/parser/logs", headers=headers)
    assert logs.status_code == 200 and logs.json() == []

    async with session_factory() as session:
        session.add(
            ParserLog(
                component="parser",
                level="info",
                event="job_created",
                message="Создана вакансия #1",
                details={"created": True},
            )
        )
        await session.commit()

    stored_logs = await client.get("/api/parser/logs", headers=headers)
    assert stored_logs.status_code == 200, stored_logs.text
    assert [row["event"] for row in stored_logs.json()] == ["job_created"]
    assert stored_logs.json()[0]["message"] == "Создана вакансия #1"

    parser_status = await client.get("/api/parser/status", headers=headers)
    assert parser_status.status_code == 200, parser_status.text

    class FakeAuthService:
        authorized = False
        stage = "code_requested"

        async def status(self, session: AsyncSession) -> dict:
            return {
                "is_authorized": self.authorized,
                "auth_state": "authorized" if self.authorized else "code_requested",
                "phone_masked": "+79990001122",
                "telegram_username": "tester_tg" if self.authorized else None,
                "collector_status": "stopped",
                "active_sources": 0,
                "api_hash": "leaked-secret-should-be-dropped",
            }

        async def send_code(self, session: AsyncSession, user: User, api_id: int, api_hash: str, phone: str) -> AuthStep:
            self.last_hash = api_hash
            return AuthStep(flow_id="flow-1", stage="code_requested", phone_masked="+799***22", message="Код отправлен")

        async def submit_code(self, session: AsyncSession, flow_id: str, code: str) -> AuthStep:
            if code == "00000":
                from app.engines.contracts import TelegramAuthError

                raise TelegramAuthError("Неверный код")
            if code == "55555":
                return AuthStep(flow_id=flow_id, stage="password_requested", message="Введите пароль 2FA")
            self.authorized = True
            return AuthStep(flow_id=flow_id, stage="completed", message="Вход выполнен")

        async def submit_password(self, session: AsyncSession, flow_id: str, password: str) -> AuthStep:
            assert password == "2fa-pass"
            self.authorized = True
            return AuthStep(flow_id=flow_id, stage="completed", message="Вход выполнен")

        async def logout(self, session: AsyncSession) -> None:
            self.authorized = False

    fake_auth = FakeAuthService()
    monkeypatch.setattr(runtime_module, "get_auth_service", lambda: fake_auth)

    initial_status = await client.get("/api/telegram/auth/status", headers=headers)
    assert initial_status.status_code == 200
    assert initial_status.json()["is_authorized"] is False
    assert initial_status.json()["phone_masked"] == "+799***22"
    assert "+79990001122" not in initial_status.text
    assert "api_hash" not in initial_status.json()

    bad_credentials = await client.post(
        "/api/telegram/credentials", headers=headers, json={"api_id": 0, "api_hash": "x", "phone": "1"}
    )
    assert bad_credentials.status_code == 422
    code_request = await client.post(
        "/api/telegram/credentials", headers=headers,
        json={"api_id": 12345, "api_hash": "0123456789abcdef", "phone": "+79990001122"},
    )
    assert code_request.status_code == 200, code_request.text
    assert code_request.json()["stage"] == "code_requested"
    assert "0123456789abcdef" not in code_request.text
    assert fake_auth.last_hash == "0123456789abcdef"

    wrong_code = await client.post(
        "/api/telegram/credentials/verify-code", headers=headers,
        json={"flow_id": "flow-1", "code": "00000"},
    )
    assert wrong_code.status_code == 400
    password_step = await client.post(
        "/api/telegram/credentials/verify-code", headers=headers,
        json={"flow_id": "flow-1", "code": "55555"},
    )
    assert password_step.json()["stage"] == "password_requested"
    password_done = await client.post(
        "/api/telegram/credentials/password", headers=headers,
        json={"flow_id": "flow-1", "password": "2fa-pass"},
    )
    assert password_done.status_code == 200
    assert password_done.json()["stage"] == "completed"
    final_status = await client.get("/api/telegram/auth/status", headers=headers)
    assert final_status.json()["is_authorized"] is True
    assert final_status.json()["telegram_username"] == "tester_tg"
    logout = await client.post("/api/telegram/logout", headers=headers)
    assert logout.status_code == 200
    after_logout = await client.get("/api/telegram/auth/status", headers=headers)
    assert after_logout.json()["is_authorized"] is False


async def test_websocket_requires_valid_token(api_env: dict) -> None:
    from starlette.testclient import TestClient
    from starlette.websockets import WebSocketDisconnect

    client: httpx.AsyncClient = api_env["client"]
    app = api_env["app"]
    tokens = await register(client, api_env["session_factory"])

    with TestClient(app) as sync_client:
        with pytest.raises(WebSocketDisconnect) as missing:
            with sync_client.websocket_connect("/api/ws"):
                pass
        assert missing.value.code == 4401
        with pytest.raises(WebSocketDisconnect):
            with sync_client.websocket_connect("/api/ws?token=bad-token"):
                pass

    async def _noop_listener(*args, **kwargs):
        return None

    import app.main as main_module

    original_listener = main_module.redis_event_listener
    main_module.redis_event_listener = _noop_listener
    try:
        with TestClient(app) as sync_client:
            with sync_client.websocket_connect(f"/api/ws?token={tokens['access_token']}") as websocket:
                hello = websocket.receive_json()
                assert hello["type"] == "connected"
                websocket.send_text("ping")
                assert websocket.receive_text() == "pong"
    finally:
        main_module.redis_event_listener = original_listener
        _ = ProcessOutcome


async def test_admin_helper_creates_admin(api_env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings
    from app.main import ensure_admin_user

    settings = get_settings()
    session_factory = api_env["session_factory"]
    real_session = get_session

    def fake_get_session_factory() -> async_sessionmaker[AsyncSession]:
        return session_factory

    import app.main as main_module

    monkeypatch.setattr(main_module, "get_session_factory", fake_get_session_factory)
    monkeypatch.setattr(settings, "admin_password", "AdminPass123!")
    monkeypatch.setattr(settings, "admin_email", "admin@example.com")
    await ensure_admin_user()
    await ensure_admin_user()
    async with session_factory() as session:
        from sqlalchemy import select

        admins = (await session.execute(select(User).where(User.email == "admin@example.com"))).scalars().all()
        assert len(admins) == 1
        assert admins[0].role == "admin"
        from app.db.models import UserSettings

        admin_settings = await session.scalar(select(UserSettings).where(UserSettings.user_id == admins[0].id))
        assert admin_settings is not None
        _ = (UserSettings, real_session)

