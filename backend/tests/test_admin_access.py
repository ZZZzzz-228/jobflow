"""Admin approval, role restrictions and shared admin data tests."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api.deps import api_limiter, auth_limiter, discovery_limiter
from app.core.config import get_settings, reload_settings
from app.db.models import Base, User
from app.db.session import create_engine_for_url, get_session, reset_engine
from app.main import create_app
from tests.conftest import TEST_PASSWORD, configure_test_env, create_job, create_source


@pytest_asyncio.fixture
async def api_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[dict]:
    configure_test_env(tmp_path, monkeypatch)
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
    engine: AsyncEngine = create_engine_for_url(get_settings().resolved_database_url)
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


async def register_pending(
    client: httpx.AsyncClient, email: str = "new@example.com", username: str = "Новый"
) -> dict:
    response = await client.post(
        "/api/auth/register",
        json={"email": email, "password": TEST_PASSWORD, "username": username},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["approval_status"] == "pending"
    assert "access_token" not in body
    return body


async def login(client: httpx.AsyncClient, email: str) -> httpx.Response:
    return await client.post("/api/auth/login", json={"email": email, "password": TEST_PASSWORD})


async def make_account(
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    email: str,
    *,
    role: str,
) -> dict:
    body = await register_pending(client, email, role)
    async with session_factory() as session:
        account = await session.get(User, body["user"]["id"])
        assert account is not None
        account.role = role
        account.approval_status = "approved"
        await session.commit()
    response = await login(client, email)
    assert response.status_code == 200, response.text
    return response.json()


def auth_headers(tokens: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


async def test_registration_waits_for_admin_approval(api_env: dict) -> None:
    client: httpx.AsyncClient = api_env["client"]
    session_factory = api_env["session_factory"]
    admin = await make_account(client, session_factory, "admin@example.com", role="admin")
    admin_headers = auth_headers(admin)

    pending = await register_pending(client, "pending@example.com")
    assert "одобрения" in pending["detail"]
    blocked = await login(client, "pending@example.com")
    assert blocked.status_code == 403
    assert "ожидает одобрения" in blocked.json()["detail"]

    listing = await client.get("/api/admin/users", headers=admin_headers)
    assert listing.status_code == 200, listing.text
    data = listing.json()
    assert data["total"] == 2 and data["pending"] == 1
    assert data["items"][0]["email"] == "pending@example.com"
    assert data["items"][0]["approval_status"] == "pending"

    pending_id = pending["user"]["id"]
    approved = await client.post(f"/api/admin/users/{pending_id}/approve", headers=admin_headers)
    assert approved.status_code == 200, approved.text
    assert approved.json()["approval_status"] == "approved"
    assert approved.json()["is_active"] is True

    logged = await login(client, "pending@example.com")
    assert logged.status_code == 200, logged.text
    user_headers = auth_headers(logged.json())
    assert (await client.get("/api/jobs", headers=user_headers)).status_code == 200

    rejected_body = await register_pending(client, "rejected@example.com")
    rejected = await client.post(
        f"/api/admin/users/{rejected_body['user']['id']}/reject", headers=admin_headers
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["approval_status"] == "rejected"
    rejected_login = await login(client, "rejected@example.com")
    assert rejected_login.status_code == 403
    assert "отклонён" in rejected_login.json()["detail"]

    pending_only = await client.get("/api/admin/users?status=pending", headers=admin_headers)
    assert pending_only.json()["items"] == [] and pending_only.json()["pending"] == 0
    rejected_only = await client.get("/api/admin/users?status=rejected", headers=admin_headers)
    assert [item["email"] for item in rejected_only.json()["items"]] == ["rejected@example.com"]

    self_reject = await client.post(f"/api/admin/users/{admin['user']['id']}/reject", headers=admin_headers)
    assert self_reject.status_code == 400
    missing = await client.post("/api/admin/users/9999/approve", headers=admin_headers)
    assert missing.status_code == 404


async def test_rejecting_approved_user_revokes_access(api_env: dict) -> None:
    client: httpx.AsyncClient = api_env["client"]
    session_factory = api_env["session_factory"]
    admin = await make_account(client, session_factory, "admin@example.com", role="admin")
    user = await make_account(client, session_factory, "user@example.com", role="user")
    user_headers = auth_headers(user)
    assert (await client.get("/api/jobs", headers=user_headers)).status_code == 200

    rejected = await client.post(
        f"/api/admin/users/{user['user']['id']}/reject", headers=auth_headers(admin)
    )
    assert rejected.status_code == 200
    blocked = await client.get("/api/jobs", headers=user_headers)
    assert blocked.status_code == 401
    assert "отклонён" in blocked.json()["detail"]
    refreshed = await client.post("/api/auth/refresh", json={"refresh_token": user["refresh_token"]})
    assert refreshed.status_code == 403
    assert (await login(client, "user@example.com")).status_code == 403


async def test_regular_user_reads_admin_data_but_cannot_manage(api_env: dict) -> None:
    client: httpx.AsyncClient = api_env["client"]
    session_factory = api_env["session_factory"]
    admin = await make_account(client, session_factory, "admin@example.com", role="admin")
    user = await make_account(client, session_factory, "user@example.com", role="user")
    admin_headers = auth_headers(admin)
    user_headers = auth_headers(user)

    async with session_factory() as session:
        source = await create_source(session, admin["user"]["id"], "python_jobs")
        job = await create_job(session, admin["user"]["id"], source, title="Shared Python Job")
        await session.commit()
        source_id, job_id = source.id, job.id

    listing = await client.get("/api/jobs", headers=user_headers)
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["id"] == job_id
    detail = await client.get(f"/api/jobs/{job_id}", headers=user_headers)
    assert detail.status_code == 200 and detail.json()["title"] == "Shared Python Job"

    sources = await client.get("/api/sources", headers=user_headers)
    assert sources.status_code == 200
    assert [item["id"] for item in sources.json()["items"]] == [source_id]
    assert (await client.get(f"/api/sources/{source_id}", headers=user_headers)).status_code == 200
    assert (await client.get(f"/api/sources/{source_id}/messages", headers=user_headers)).status_code == 200
    assert (await client.get(f"/api/sources/{source_id}/stats", headers=user_headers)).status_code == 200

    stats = await client.get("/api/statistics?days=7", headers=user_headers)
    assert stats.status_code == 200 and stats.json()["total_jobs"] == 1
    dashboard = await client.get("/api/statistics/dashboard?days=7", headers=user_headers)
    assert dashboard.status_code == 200 and dashboard.json()["total_jobs"] == 1

    forbidden = [
        ("POST", "/api/sources", {"username": "my_own_channel"}),
        ("PATCH", f"/api/sources/{source_id}", {"title": "Hijacked"}),
        ("DELETE", f"/api/sources/{source_id}", None),
        ("POST", f"/api/sources/{source_id}/pause", None),
        ("POST", f"/api/sources/{source_id}/resume", None),
        ("POST", f"/api/sources/{source_id}/check", None),
        ("PATCH", f"/api/jobs/{job_id}", {"status": "archived"}),
        ("DELETE", f"/api/jobs/{job_id}", None),
        ("POST", "/api/jobs/bulk-delete", {"ids": [job_id]}),
        ("GET", "/api/admin/users", None),
        ("POST", f"/api/admin/users/{user['user']['id']}/approve", None),
    ]
    for method, path, payload in forbidden:
        response = await client.request(method, path, headers=user_headers, json=payload)
        assert response.status_code == 403, (method, path, response.status_code, response.text)
        assert "Требуются права администратора" in response.json()["detail"]

    for method, path, payload in (
        ("GET", "/api/keywords", None),
        ("GET", "/api/keyword-groups", None),
        ("GET", "/api/parser/status", None),
        ("POST", "/api/discovery/search", {"query": "python"}),
        ("POST", "/api/discovery/candidates/1/approve", None),
    ):
        response = await client.request(method, path, headers=user_headers, json=payload)
        assert response.status_code == 403, (method, path, response.status_code, response.text)

    favorite = await client.post(f"/api/jobs/{job_id}/favorite", headers=user_headers)
    assert favorite.status_code == 200 and favorite.json()["is_favorite"] is True
    user_favorites = await client.get("/api/jobs?only_favorites=true", headers=user_headers)
    assert user_favorites.json()["total"] == 1
    admin_favorites = await client.get("/api/jobs?only_favorites=true", headers=admin_headers)
    assert admin_favorites.json()["total"] == 0
    admin_listing = await client.get("/api/jobs", headers=admin_headers)
    assert admin_listing.json()["items"][0]["is_favorite"] is False
    unfavorite = await client.delete(f"/api/jobs/{job_id}/favorite", headers=user_headers)
    assert unfavorite.status_code == 200 and unfavorite.json()["is_favorite"] is False

    created = await client.post("/api/sources", headers=admin_headers, json={"username": "admin_only"})
    assert created.status_code == 201, created.text
    patched = await client.patch(f"/api/jobs/{job_id}", headers=admin_headers, json={"status": "relevant"})
    assert patched.status_code == 200 and patched.json()["status"] == "relevant"
    deleted = await client.delete(f"/api/jobs/{job_id}", headers=admin_headers)
    assert deleted.status_code == 200
    assert (await client.get("/api/jobs", headers=user_headers)).json()["total"] == 0
