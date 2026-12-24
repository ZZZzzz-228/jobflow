"""Single-instance collector lock backed by filelock with optional Redis NX."""

from __future__ import annotations

import inspect
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from filelock import FileLock
from filelock import Timeout as FileLockTimeout

from app.core.config import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class SessionLockError(RuntimeError):
    """Raised when another collector instance already owns the session lock."""


def _safe_name(name: str | None) -> str:
    candidate = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(name or "").strip()).strip("._")
    return candidate or "jobagg"


class SessionLock:
    """Non-blocking file lock plus optional Redis SET NX with TTL."""

    def __init__(
        self,
        session_name: str = "jobagg",
        *,
        session_dir: Path | str | None = None,
        settings: Settings | None = None,
        redis_client_factory: Callable[..., Any] | None = None,
    ) -> None:
        self._settings = settings
        self._redis_client_factory = redis_client_factory
        self.session_name = _safe_name(session_name)
        cfg = self._get_settings()
        self.session_dir = Path(session_dir or cfg.telegram_session_dir)
        self.lock_path = self.session_dir / f"{self.session_name}.lock"
        self._file_lock = FileLock(str(self.lock_path), timeout=0)
        self._file_held = False
        self._acquired = False
        self._redis: Any | None = None
        self._instance_id: str | None = None
        self._redis_key = f"{cfg.instance_lock_key}:{self.session_name}"

    def _get_settings(self) -> Settings:
        return self._settings or get_settings()

    @property
    def locked(self) -> bool:
        return self._acquired

    async def _make_redis(self) -> Any:
        cfg = self._get_settings()
        if not cfg.redis_url:
            raise SessionLockError("Redis не настроен для распределённой блокировки.")
        if self._redis_client_factory is not None:
            created = self._redis_client_factory(cfg.redis_url)
            if inspect.isawaitable(created):
                return await created
            return created
        import redis.asyncio as aioredis

        return aioredis.from_url(cfg.redis_url, decode_responses=True)

    async def _close_redis(self) -> None:
        client = self._redis
        self._redis = None
        if client is None:
            return
        try:
            close = getattr(client, "aclose", None) or getattr(client, "close", None)
            if close is not None:
                result = close()
                if inspect.isawaitable(result):
                    await result
        except Exception as exc:
            logger.debug("Redis lock close failed: %s", type(exc).__name__)

    def _release_file_lock(self) -> None:
        if not self._file_held:
            return
        try:
            self._file_lock.release()
        except Exception as exc:
            logger.debug("File lock release failed: %s", type(exc).__name__)
        finally:
            self._file_held = False

    async def acquire(self, instance_id: str | None = None) -> None:
        """Acquire the session lock or raise SessionLockError immediately."""
        if self._acquired:
            if instance_id:
                self._instance_id = instance_id
            return
        self._instance_id = instance_id or self._instance_id
        try:
            self.session_dir.mkdir(parents=True, exist_ok=True)
            self._file_lock.acquire(timeout=0)
            self._file_held = True
        except FileLockTimeout as exc:
            raise SessionLockError(
                "Другая копия коллектора уже использует сессию Telegram."
            ) from exc
        except OSError as exc:
            raise SessionLockError("Не удалось создать файл блокировки сессии Telegram.") from exc

        cfg = self._get_settings()
        if cfg.redis_enabled:
            try:
                client = await self._make_redis()
                self._redis = client
                ttl = max(1, int(cfg.instance_lock_ttl_seconds))
                acquired = await client.set(
                    self._redis_key,
                    self._instance_id or "collector",
                    nx=True,
                    ex=ttl,
                )
                if not acquired:
                    await self._close_redis()
                    self._release_file_lock()
                    raise SessionLockError(
                        "Другая копия коллектора уже удерживает блокировку сессии Telegram."
                    )
            except SessionLockError:
                await self._close_redis()
                self._release_file_lock()
                raise
            except Exception as exc:
                await self._close_redis()
                self._release_file_lock()
                raise SessionLockError(
                    "Не удалось получить распределённую блокировку сессии Telegram."
                ) from exc
        self._acquired = True

    async def refresh(self) -> bool:
        """Extend the Redis lock TTL when the same instance still owns it."""
        if not self._acquired:
            return False
        if self._redis is None:
            return True
        if not self._instance_id:
            return False
        cfg = self._get_settings()
        ttl = max(1, int(cfg.instance_lock_ttl_seconds))
        script = (
            "if redis.call('get', KEYS[1]) == ARGV[1] then "
            "return redis.call('expire', KEYS[1], ARGV[2]) else return 0 end"
        )
        try:
            result = await self._redis.eval(script, 1, self._redis_key, self._instance_id, ttl)
        except Exception as exc:
            raise SessionLockError(
                "Не удалось продлить распределённую блокировку сессии Telegram."
            ) from exc
        return bool(int(result or 0))

    async def release(self) -> None:
        """Release the Redis key owned by this instance and the file lock."""
        client = self._redis
        if client is not None and self._instance_id:
            script = (
                "if redis.call('get', KEYS[1]) == ARGV[1] then "
                "return redis.call('del', KEYS[1]) else return 0 end"
            )
            try:
                await client.eval(script, 1, self._redis_key, self._instance_id)
            except Exception as exc:
                logger.debug("Redis lock release failed: %s", type(exc).__name__)
        await self._close_redis()
        self._release_file_lock()
        self._acquired = False

    async def __aenter__(self) -> SessionLock:
        await self.acquire(self._instance_id)
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.release()


__all__ = ["SessionLock", "SessionLockError"]
