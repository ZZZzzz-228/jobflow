r"""Idempotent creation of the initial administrator account.

Usage (from the repository root or backend/):
    backend\.venv\Scripts\python.exe scripts\init_admin.py
Inside Docker:
    docker compose exec backend python /app/scripts/init_admin.py

The password is read from ADMIN_PASSWORD (or --password) and is never printed.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
# Local checkout: app/ lives in backend/. Docker image: app/ is copied to /app/app next to /app/scripts.
for _candidate in (BACKEND_DIR, ROOT):
    if (_candidate / "app").is_dir() and str(_candidate) not in sys.path:
        sys.path.insert(0, str(_candidate))


async def ensure_admin(email: str, password: str, username: str) -> tuple[str, str]:
    from sqlalchemy import select

    # Resolve relative DATA_DIR paths and backend/.env exactly like other backend entry points.
    if BACKEND_DIR.is_dir():
        os.chdir(BACKEND_DIR)
    from app.core.config import get_settings
    from app.core.security import hash_password
    from app.db.models import User, UserSettings
    from app.db.session import get_session_factory, reset_engine

    settings = get_settings()
    settings.ensure_directories()
    email_clean = email.strip().lower()
    if not email_clean or "@" not in email_clean:
        raise ValueError("ADMIN_EMAIL must be a valid email address")
    if len(password) < 8:
        raise ValueError("ADMIN_PASSWORD must contain at least 8 characters")
    try:
        async with get_session_factory()() as session:
            existing = (await session.execute(select(User).where(User.email == email_clean))).scalar_one_or_none()
            if existing is not None:
                if existing.role != "admin":
                    existing.role = "admin"
                    await session.commit()
                    return ("promoted", email_clean)
                return ("exists", email_clean)
            user = User(
                email=email_clean,
                username=(username or "admin").strip() or "admin",
                password_hash=hash_password(password),
                role="admin",
                is_active=True,
            )
            user.settings = UserSettings()
            session.add(user)
            await session.commit()
            return ("created", email_clean)
    finally:
        await reset_engine()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create the initial JobFlow administrator (idempotent).")
    parser.add_argument("--email", default=os.getenv("ADMIN_EMAIL", "admin@example.com"))
    parser.add_argument("--password", default=os.getenv("ADMIN_PASSWORD", ""))
    parser.add_argument("--username", default=os.getenv("ADMIN_USERNAME", "admin"))
    args = parser.parse_args(argv)
    if not args.password:
        print("ADMIN_PASSWORD is not set. Provide it in .env or pass --password.", file=sys.stderr)
        return 2
    try:
        action, email = asyncio.run(ensure_admin(args.email, args.password, args.username))
    except ValueError as exc:
        print(f"Cannot create admin: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # pragma: no cover - operational error
        print(f"Admin bootstrap failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    if action == "exists":
        print(f"Administrator {email} already exists")
    elif action == "promoted":
        print(f"User {email} promoted to administrator")
    else:
        print(f"Administrator {email} created")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

