"""Telegram gateway abstraction and a lazy Telethon implementation.

The collector and authorization service depend only on ``TelegramGateway``.
Tests inject in-memory fakes; production code uses ``TelethonGateway`` without
importing Telethon until a real connection is required.
"""

from __future__ import annotations

import asyncio
import inspect
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class TelegramGatewayError(Exception):
    """Base gateway error carrying a user-safe message."""


class TelegramConnectionError(TelegramGatewayError):
    """Transient network failure that should trigger a reconnect."""


class FloodWaitError(TelegramGatewayError):
    """Telegram asked the client to pause for a number of seconds."""

    def __init__(self, seconds: int, message: str | None = None) -> None:
        self.seconds = max(1, int(seconds))
        super().__init__(message or f"Telegram попросил подождать {self.seconds} с")


class PhoneCodeInvalidError(TelegramGatewayError):
    """The submitted login code is invalid."""


class PhoneCodeExpiredError(TelegramGatewayError):
    """The submitted login code has expired."""


class PasswordHashInvalidError(TelegramGatewayError):
    """The submitted two-factor password is invalid."""


class SessionPasswordNeededError(TelegramGatewayError):
    """The account requires a two-factor password after the code."""


class TelegramGateway(ABC):
    """Minimal async interface shared by real and fake Telegram clients."""

    @abstractmethod
    async def connect(self) -> None:
        """Open the underlying Telegram connection."""

    @abstractmethod
    async def disconnect(self) -> None:
        """Close the underlying Telegram connection."""

    @abstractmethod
    def is_connected(self) -> bool:
        """Return whether the gateway currently has an open connection."""

    @abstractmethod
    async def get_me(self) -> Any:
        """Return the currently authorized Telegram account."""

    @abstractmethod
    async def get_entity(self, entity: str | int) -> Any:
        """Resolve a username or chat id to a Telegram entity."""

    @abstractmethod
    def iter_messages(
        self,
        chat: Any,
        *,
        limit: int | None = None,
        offset_date: datetime | None = None,
        min_id: int = 0,
    ) -> AsyncIterator[Any]:
        """Iterate messages for a chat in ascending order."""

    async def qr_login(self) -> Any:
        raise NotImplementedError

    @abstractmethod
    async def send_code_request(self, phone: str) -> str:
        """Ask Telegram to send a login code and return its phone_code_hash."""

    @abstractmethod
    async def sign_in(
        self,
        phone: str | None = None,
        code: str | None = None,
        *,
        password: str | None = None,
        phone_code_hash: str | None = None,
    ) -> Any:
        """Complete a login step with a code or a two-factor password."""

    @abstractmethod
    def add_event_handler(
        self,
        callback: Callable[[Any], Awaitable[None] | None],
    ) -> Any:
        """Subscribe a callback receiving new message objects."""

    @abstractmethod
    def remove_event_handler(
        self,
        callback: Callable[[Any], Awaitable[None] | None],
    ) -> None:
        """Unsubscribe a previously registered new-message callback."""

    def on_new_message(
        self,
        callback: Callable[[Any], Awaitable[None] | None],
    ) -> Any:
        """Alias for ``add_event_handler`` used by simple fake gateways."""
        return self.add_event_handler(callback)


class TelethonGateway(TelegramGateway):
    """Telethon-backed gateway using a SQLite session file on disk."""

    def __init__(self, api_id: int, api_hash: str, session_file: str | Path) -> None:
        self._api_id = int(api_id)
        self._api_hash = str(api_hash)
        path = Path(session_file)
        if path.suffix != ".session":
            path = path.with_suffix(path.suffix + ".session" if path.suffix else ".session")
        self.session_path = path
        self._client: Any | None = None
        self._handlers: dict[Callable[[Any], Awaitable[None] | None], Callable[[Any], Awaitable[None]]] = {}

    def _require_client(self) -> Any:
        if self._client is None:
            raise TelegramGatewayError("Telegram-клиент не подключён.")
        return self._client

    @staticmethod
    def _translate_exception(exc: Exception) -> TelegramGatewayError:
        """Convert Telethon and network errors into safe gateway errors."""
        name = type(exc).__name__
        if name == "FloodWaitError":
            try:
                return FloodWaitError(int(getattr(exc, "seconds", 1) or 1))
            except (TypeError, ValueError):
                return FloodWaitError(1)
        if name == "PhoneCodeInvalidError":
            return PhoneCodeInvalidError("Неверный код подтверждения Telegram.")
        if name == "PhoneCodeExpiredError":
            return PhoneCodeExpiredError("Срок действия кода подтверждения истёк.")
        if name == "PasswordHashInvalidError":
            return PasswordHashInvalidError("Неверный пароль двухфакторной аутентификации.")
        if name == "SessionPasswordNeededError":
            return SessionPasswordNeededError("Для входа требуется пароль двухфакторной аутентификации.")
        if name in {"PhoneNumberInvalidError", "PhoneNumberBannedError"}:
            return TelegramGatewayError("Telegram отклонил номер телефона.")
        if name in {"ApiIdInvalidError", "ApiIdPublishedFloodError"}:
            return TelegramGatewayError("Неверные api_id или api_hash Telegram.")
        if name in {"AuthKeyUnregisteredError", "UserDeactivatedError", "UserDeactivatedBanError"}:
            return TelegramGatewayError("Сессия Telegram не авторизована или заблокирована.")
        if isinstance(exc, (ConnectionError, TimeoutError, OSError, asyncio.TimeoutError)):
            return TelegramConnectionError("Нет соединения с Telegram. Повторите попытку.")
        if name in {"ServerError", "TimedOutError", "ConnectionError", "NetworkMigrateError"}:
            return TelegramConnectionError("Нет соединения с Telegram. Повторите попытку.")
        return TelegramGatewayError("Не удалось выполнить запрос к Telegram. Повторите попытку.")

    async def connect(self) -> None:
        if self._client is not None and self._client.is_connected():
            return
        try:
            from telethon import TelegramClient
        except ImportError as exc:  # pragma: no cover - dependency declared in pyproject
            raise TelegramGatewayError("Библиотека Telethon не установлена.") from exc

        self.session_path.parent.mkdir(parents=True, exist_ok=True)
        client: Any | None = None
        try:
            # Await the durable insert before dispatching the next live event.
            client = TelegramClient(str(self.session_path), self._api_id, self._api_hash, sequential_updates=True)
            await client.connect()
            self._client = client
            self._register_handlers_on_client()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if client is not None:
                try:
                    await client.disconnect()
                except Exception:
                    pass
            raise self._translate_exception(exc) from exc

    async def disconnect(self) -> None:
        client = self._client
        self._client = None
        if client is None:
            return
        try:
            await client.disconnect()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            raise self._translate_exception(exc) from exc

    def is_connected(self) -> bool:
        return bool(self._client is not None and self._client.is_connected())

    async def get_me(self) -> Any:
        client = self._require_client()
        try:
            return await client.get_me()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            raise self._translate_exception(exc) from exc

    async def get_entity(self, entity: str | int) -> Any:
        client = self._require_client()
        try:
            return await client.get_entity(entity)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            raise self._translate_exception(exc) from exc

    def iter_messages(
        self,
        chat: Any,
        *,
        limit: int | None = None,
        offset_date: datetime | None = None,
        min_id: int = 0,
    ) -> AsyncIterator[Any]:
        return self._iter_messages(chat, limit=limit, offset_date=offset_date, min_id=min_id)

    async def _iter_messages(
        self,
        chat: Any,
        *,
        limit: int | None,
        offset_date: datetime | None,
        min_id: int,
    ) -> AsyncIterator[Any]:
        client = self._require_client()
        try:
            # Telethon treats offset_date as an upper bound by default. Reversing
            # makes it a lower bound and returns messages oldest -> newest, which
            # matches initial import (cutoff date) and catch-up (min_id).
            iterator = client.iter_messages(
                chat,
                limit=limit,
                offset_date=offset_date,
                min_id=min_id or 0,
                reverse=True,
            )
            async for message in iterator:
                yield message
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            raise self._translate_exception(exc) from exc

    async def send_code_request(self, phone: str) -> str:
        client = self._require_client()
        try:
            sent = await client.send_code_request(phone)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            raise self._translate_exception(exc) from exc
        code_hash = sent if isinstance(sent, str) else getattr(sent, "phone_code_hash", None)
        if not code_hash:
            raise TelegramGatewayError("Telegram не вернул идентификатор кода подтверждения.")
        return str(code_hash)

    async def sign_in(
        self,
        phone: str | None = None,
        code: str | None = None,
        *,
        password: str | None = None,
        phone_code_hash: str | None = None,
    ) -> Any:
        client = self._require_client()
        try:
            if password is not None:
                return await client.sign_in(password=password)
            return await client.sign_in(phone=phone, code=code, phone_code_hash=phone_code_hash)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            raise self._translate_exception(exc) from exc

    async def qr_login(self) -> Any:
        try:
            return await self._require_client().qr_login()
        except Exception as exc:
            raise self._translate_exception(exc) from exc

    def _make_handler(
        self,
        callback: Callable[[Any], Awaitable[None] | None],
    ) -> Callable[[Any], Awaitable[None]]:
        async def handler(event: Any) -> None:
            message = getattr(event, "message", event)
            result = callback(message)
            if inspect.isawaitable(result):
                await result

        return handler

    def _register_handlers_on_client(self) -> None:
        if self._client is None or not self._handlers:
            return
        try:
            from telethon import events
        except ImportError:  # pragma: no cover - telethon is a declared dependency
            return
        for handler in self._handlers.values():
            self._client.add_event_handler(handler, events.NewMessage())

    def add_event_handler(
        self,
        callback: Callable[[Any], Awaitable[None] | None],
    ) -> Any:
        handler = self._handlers.get(callback)
        if handler is None:
            handler = self._make_handler(callback)
            self._handlers[callback] = handler
            if self._client is not None:
                from telethon import events

                self._client.add_event_handler(handler, events.NewMessage())
        return callback

    def remove_event_handler(
        self,
        callback: Callable[[Any], Awaitable[None] | None],
    ) -> None:
        handler = self._handlers.pop(callback, None)
        if handler is not None and self._client is not None:
            try:
                self._client.remove_event_handler(handler)
            except Exception:
                logger.debug("Telethon handler removal failed", exc_info=True)

    def on_new_message(
        self,
        callback: Callable[[Any], Awaitable[None] | None],
    ) -> Any:
        return self.add_event_handler(callback)


def session_path_for(session_name: str, directory: Path | None = None) -> Path:
    """Build a safe ``{session_name}.session`` path inside the session directory."""
    base = directory or get_settings().telegram_session_dir
    return Path(base) / f"{session_name}.session"


__all__ = [
    "FloodWaitError",
    "PasswordHashInvalidError",
    "PhoneCodeExpiredError",
    "PhoneCodeInvalidError",
    "SessionPasswordNeededError",
    "TelegramConnectionError",
    "TelegramGateway",
    "TelegramGatewayError",
    "TelethonGateway",
    "session_path_for",
]
