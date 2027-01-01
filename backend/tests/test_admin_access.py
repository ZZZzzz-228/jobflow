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
from tests.conftest import TEST_PASSWORD, configure_test_env, create_job, create_source, register_verified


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


async def login(client: httpx.AsyncClient, email: str) -> httpx.Response:
    return await client.post("/api/auth/login", json={"email": email, "password": TEST_PASSWORD})


async def make_account(
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    email: str,
    *,
    role: str,
) -> dict:
    body = await register_verified(client, email, role)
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


async def test_personal_responses_and_russian_filters(api_env: dict) -> None:
    client, factory = api_env["client"], api_env["session_factory"]
    admin = await make_account(client, factory, "owner@example.com", role="admin")
    viewer = await make_account(client, factory, "viewer@example.com", role="user")
    headers = auth_headers(viewer)
    async with factory() as session:
        job = await create_job(
            session, admin["user"]["id"], title="Менеджер", location="Орёл",
            extra={"matched_keywords": ["Переговоры"]},
        )
        await create_job(session, admin["user"]["id"], title="Другой")
        await session.commit()

    async def listing(**params):
        response = await client.get("/api/jobs", headers=headers, params=params)
        assert response.status_code == 200
        return response.json()

    assert (await listing(q="менеджер", location="ОРЁЛ", keyword="переговоры"))["total"] == 1
    assert (await listing(q="МЕНЕДЖЕР"))["items"][0]["id"] == job.id
    assert (await listing(responses="all"))["total"] == 0
    path = f"/api/jobs/{job.id}"
    for action in ("opened", "applied", "opened"):
        assert (await client.post(f"{path}/activity/{action}", headers=headers)).status_code == 200
    detail = (await client.get(path, headers=headers)).json()
    assert detail["opened_at"] and detail["applied_at"]
    assert (await listing(responses="opened"))["total"] == 0
    assert (await listing(responses="applied", page_size=1))["items"][0]["applied_at"] == detail["applied_at"]
    assert (await listing(responses="all"))["total"] == 1
    assert (await client.get("/api/jobs?responses=all", headers=auth_headers(admin))).json()["total"] == 0
    assert (await client.get(path, headers=auth_headers(admin))).json()["opened_at"] is None
    assert (await client.post(f"{path}/activity/undo", headers=headers)).status_code == 200
    assert (await listing(responses="opened"))["total"] == 1
    assert (await listing(responses="applied"))["total"] == 0
    assert (await client.post("/api/parser/retry", headers=headers)).status_code == 403


async def test_legacy_pending_account_can_confirm_email(api_env: dict) -> None:
    client: httpx.AsyncClient = api_env["client"]
    session_factory = api_env["session_factory"]
    admin = await make_account(client, session_factory, "admin@example.com", role="admin")
    admin_headers = auth_headers(admin)

    from app.core.security import hash_password

    async with session_factory() as session:
        pending = User(email="pending@example.com", username="Old", password_hash=hash_password(TEST_PASSWORD),
                       role="user", approval_status="pending", is_active=True)
        session.add(pending)
        await session.commit()
        old_id = pending.id
    blocked = await login(client, "pending@example.com")
    assert blocked.status_code == 403 and "подтвердите почту" in blocked.json()["detail"]
    registered = await register_verified(client, "pending@example.com", "Новый")
    assert registered["user"]["id"] == old_id and registered["user"]["username"] == "Новый"
    assert (await login(client, "pending@example.com")).status_code == 200
    rejected_body = await register_verified(client, "rejected@example.com", "Rejected")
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


async def test_hidden_jobs_are_personal_and_restore_without_changing_favorites(api_env: dict) -> None:
    client: httpx.AsyncClient = api_env["client"]
    factory = api_env["session_factory"]
    admin = await make_account(client, factory, "admin@example.com", role="admin")
    user = await make_account(client, factory, "user@example.com", role="user")
    admin_headers, user_headers = auth_headers(admin), auth_headers(user)
    async with factory() as session:
        shared = await create_job(session, admin["user"]["id"], title="Shared job", status="relevant")
        other = await create_job(session, user["user"]["id"], title="Other job")
        await session.commit()

    path = f"/api/jobs/{shared.id}"
    for method in ("POST", "DELETE"):
        assert (await client.request(method, f"{path}/hidden")).status_code == 401
        outside = await client.request(method, f"/api/jobs/{other.id}/hidden", headers=admin_headers)
        assert outside.status_code == 404
    assert (await client.post(f"{path}/favorite", headers=user_headers)).status_code == 200
    for _ in range(2):
        assert (await client.post(f"{path}/hidden", headers=user_headers)).json() == {"hidden": True}

    hidden = "/api/jobs?only_hidden=true"
    assert (await client.get("/api/jobs", headers=user_headers)).json()["total"] == 0
    assert (await client.get("/api/jobs", headers=admin_headers)).json()["total"] == 1
    assert (await client.get(hidden, headers=admin_headers)).json()["total"] == 0
    favorites = (await client.get(f"{hidden}&only_favorites=true", headers=user_headers)).json()
    assert [job["id"] for job in favorites["items"]] == [shared.id]
    assert favorites["items"][0]["status"] == "relevant"

    assert (await client.post(f"{path}/hidden", headers=admin_headers)).json() == {"hidden": True}
    for _ in range(2):
        assert (await client.delete(f"{path}/hidden", headers=user_headers)).json() == {"hidden": False}
    assert (await client.get(hidden, headers=user_headers)).json()["total"] == 0
    assert (await client.get(hidden, headers=admin_headers)).json()["total"] == 1
    restored = (await client.get("/api/jobs?only_favorites=true", headers=user_headers)).json()
    assert [job["id"] for job in restored["items"]] == [shared.id]
    assert (await client.delete(path, headers=admin_headers)).status_code == 200
    assert (await client.get(hidden, headers=admin_headers)).json()["total"] == 0
    assert (await client.post(f"{path}/hidden", headers=user_headers)).status_code == 404


async def test_visibility_filters_before_pagination_and_csv_export(api_env: dict) -> None:
    client: httpx.AsyncClient = api_env["client"]
    factory = api_env["session_factory"]
    admin = await make_account(client, factory, "admin@example.com", role="admin")
    headers = auth_headers(admin)
    async with factory() as session:
        jobs = [await create_job(session, admin["user"]["id"], title=f"Role {i}") for i in range(5)]
        await session.commit()
    for job in (jobs[0], jobs[2]):
        response = await client.post(f"/api/jobs/{job.id}/hidden", headers=headers)
        assert response.status_code == 200

    for hidden, expected in ((False, [1, 3, 4]), (True, [0, 2])):
        params = {"only_hidden": True} if hidden else {}
        listing = {**params, "sort": "title", "order": "asc", "page_size": 2}
        first = (await client.get("/api/jobs", params=listing, headers=headers)).json()
        assert first["total"] == len(expected)
        assert first["pages"] == (len(expected) + 1) // 2
        assert [item["id"] for item in first["items"]] == [jobs[i].id for i in expected[:2]]
        second = (await client.get("/api/jobs", params={**listing, "page": 2}, headers=headers)).json()
        assert [item["id"] for item in second["items"]] == [jobs[i].id for i in expected[2:]]
        export = await client.get("/api/jobs/export", params=params, headers=headers)
        assert export.status_code == 200
        assert [i for i, job in enumerate(jobs) if job.title in export.text] == expected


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
