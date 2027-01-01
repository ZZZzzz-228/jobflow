"""FastAPI dependencies: database session, current user, admin and rate limiting."""

from __future__ import annotations

from collections import deque
from collections.abc import Awaitable, Callable
from time import monotonic

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.security import TokenError, decode_token
from app.db.models import User, UserSettings
from app.db.session import get_session

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_session),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Требуется авторизация",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_token(credentials.credentials, expected_type="access")
    except TokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Недействительный или истёкший токен",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="Недействительный токен") from exc
    result = await session.execute(
        select(User)
        .where(User.id == user_id)
        .options(selectinload(User.settings))
    )
    user = result.scalar_one_or_none()
    if user is None or user.deleted_at is not None:
        raise HTTPException(status_code=401, detail="Пользователь не найден или отключён")
    if user.approval_status != "approved":
        detail = (
            "Повторите регистрацию и подтвердите почту кодом."
            if user.approval_status == "pending"
            else "Доступ к сайту отклонён администратором"
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)
    if not user.is_active:
        raise HTTPException(status_code=401, detail="Пользователь не найден или отключён")
    if user.settings is None:
        settings_row = UserSettings(user_id=user.id)
        session.add(settings_row)
        await session.flush()
        user.settings = settings_row
    return user


async def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Требуются права администратора")
    return user


async def resolve_data_owner_id(session: AsyncSession, user: User) -> int:
    """Return the account whose sources and vacancies the requester works with.

    Administrators own the shared dataset. Regular users read the dataset of the
    first active approved administrator. When no administrator exists, the user's
    own data is used so isolated environments keep working.
    """
    if user.role == "admin":
        return user.id
    admin_id = (
        await session.execute(
            select(User.id)
            .where(
                User.role == "admin",
                User.approval_status == "approved",
                User.is_active.is_(True),
                User.deleted_at.is_(None),
            )
            .order_by(User.id.asc())
            .limit(1)
        )
    ).scalar_one_or_none()
    return admin_id if admin_id is not None else user.id


class RateLimiter:
    """Small sliding-window limiter keyed by client identifier (in-memory)."""

    def __init__(self, limit: Callable[[], int], window_seconds: float = 60.0) -> None:
        self._limit = limit
        self._window = window_seconds
        self._hits: dict[str, deque[float]] = {}

    def reset(self) -> None:
        self._hits.clear()

    def check(self, key: str) -> tuple[bool, int]:
        now = monotonic()
        limit = max(1, self._limit())
        bucket = self._hits.setdefault(key, deque())
        cutoff = now - self._window
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            retry_after = max(1, int(self._window - (now - bucket[0])) + 1)
            return False, retry_after
        bucket.append(now)
        if len(self._hits) > 10_000:
            for stale_key in [k for k, v in self._hits.items() if not v or v[-1] <= cutoff][:5_000]:
                self._hits.pop(stale_key, None)
        return True, 0


auth_limiter = RateLimiter(lambda: get_settings().rate_limit_auth_per_minute)
api_limiter = RateLimiter(lambda: get_settings().rate_limit_api_per_minute)
discovery_limiter = RateLimiter(lambda: get_settings().rate_limit_discovery_per_minute)


def client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if forwarded:
        return forwarded
    host = request.headers.get("x-real-ip", "").strip()
    if host:
        return host
    return request.client.host if request.client else "unknown"


def enforce_rate_limit(limiter: RateLimiter) -> Callable[[Request], Awaitable[None]]:
    async def dependency(request: Request) -> None:
        allowed, retry_after = limiter.check(client_key(request))
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Слишком много запросов. Повторите позже.",
                headers={"Retry-After": str(retry_after)},
            )

    return dependency


_auth_dependency = enforce_rate_limit(auth_limiter)
_discovery_dependency = enforce_rate_limit(discovery_limiter)
_api_dependency = enforce_rate_limit(api_limiter)


async def auth_rate_limit(request: Request) -> None:
    await _auth_dependency(request)


async def api_rate_limit(request: Request) -> None:
    await _api_dependency(request)


async def discovery_rate_limit(request: Request) -> None:
    await _discovery_dependency(request)

