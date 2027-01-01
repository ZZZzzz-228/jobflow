"""Create isolated load-test users and tokens inside the backend container.

Run with:
    docker compose cp perf/prepare_users.py backend:/tmp/prepare_users.py
    docker compose exec -T backend sh -lc "PYTHONPATH=/app python /tmp/prepare_users.py"

The script is idempotent: existing load.userNN@jobflow.test accounts are reused.
It never sends email and never touches real accounts.
"""

from __future__ import annotations

import asyncio
import json
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select

from app.core.security import create_token, hash_password
from app.db.models import User, UserSettings
from app.db.session import get_session_factory

PASSWORD = "JfLoad!2026#test"
COUNT = 12
DOMAIN = "jobflow-load.ru"
OUT = Path("/tmp/perf_data")


async def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    session_factory = get_session_factory()
    users: list[dict] = []
    async with session_factory() as session:
        password_hash = await asyncio.to_thread(hash_password, PASSWORD)
        for index in range(1, COUNT + 1):
            email = f"load.user{index:02d}@{DOMAIN}"
            user = await session.scalar(select(User).where((User.email == email) | (User.username == f"load_user_{index:02d}")))
            if user is None:
                user = User(
                    email=email,
                    username=f"load_user_{index:02d}",
                    password_hash=password_hash,
                    role="user",
                    approval_status="approved",
                    is_active=True,
                )
                session.add(user)
                await session.flush()
            else:
                user.password_hash = password_hash
                user.role = "user"
                user.approval_status = "approved"
                user.is_active = True
                user.deleted_at = None
            has_settings = await session.scalar(select(UserSettings.user_id).where(UserSettings.user_id == user.id))
            if has_settings is None:
                session.add(UserSettings(user_id=user.id))
            await session.flush()
            access = create_token(user.id, "access", expires_delta=timedelta(hours=12), extra={"role": user.role})
            refresh = create_token(user.id, "refresh", expires_delta=timedelta(days=7))
            users.append({
                "id": user.id, "email": email, "username": user.username,
                "password": PASSWORD, "access_token": access, "refresh_token": refresh,
            })
        admin = await session.scalar(select(User).where(User.email == "admin@example.com"))
        if admin is None:
            raise SystemExit("admin@example.com not found")
        admin_access = create_token(admin.id, "access", expires_delta=timedelta(hours=12), extra={"role": admin.role})
        admin_refresh = create_token(admin.id, "refresh", expires_delta=timedelta(days=7))
        await session.commit()
    (OUT / "users.json").write_text(json.dumps(users, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "admin_token.txt").write_text(admin_access, encoding="utf-8")
    (OUT / "admin_refresh.txt").write_text(admin_refresh, encoding="utf-8")
    print(json.dumps({"created_or_updated": len(users), "admin_id": admin.id, "out": str(OUT)}, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
