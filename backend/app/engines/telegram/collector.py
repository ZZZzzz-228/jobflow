"""Telegram collector: initial history import, live monitoring and recovery."""

from __future__ import annotations

import asyncio
import inspect
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.core.time import as_utc, utcnow
from app.db.models import CollectorState, ParserLog, Source, TelegramMessage
from app.engines.contracts import ProcessOutcome
from app.engines.telegram import state as collector_state
from app.engines.telegram.credentials import (
    AuthorizedCredential,
    load_authorized_credential,
    session_file_for,
)
from app.engines.telegram.gateway import (
    FloodWaitError,
    TelegramConnectionError,
    TelegramGateway,
    TelegramGatewayError,
)
from app.engines.telegram.lock import SessionLock, SessionLockError
from app.services.ws_manager import publish_event

logger = get_logger(__name__)

EventCallback = Callable[[str, dict[str, Any]], Awaitable[None] | None]


def _attr(obj: Any, *names: str, default: Any = None) -> Any:
    """Read the first present attribute or dict key from a raw message-like object."""
    if obj is None:
        return default
    if isinstance(obj, dict):
        for name in names:
            if name in obj:
                return obj[name]
        return default
    for name in names:
        if hasattr(obj, name):
            return getattr(obj, name)
    return default


def _normalize_raw_message(raw: Any, *, chat_id: int | None = None) -> dict[str, Any] | None:
    """Extract id/text/date/chat_id from a Telethon message, event or plain dict."""
    if raw is None:
        return None
    event_message = _attr(raw, "message", default=None)
    if event_message is not None and not isinstance(event_message, (str, bytes)):
        raw = event_message
    raw_id = _attr(raw, "id", "telegram_message_id", "message_id", default=None)
    try:
        message_id = int(raw_id)
    except (TypeError, ValueError):
        return None
    if message_id <= 0:
        return None
    text = _attr(raw, "text", "message", default="") or ""
    published = _attr(raw, "date", "published_at", default=None)
    if isinstance(published, str):
        try:
            published = datetime.fromisoformat(published.replace("Z", "+00:00"))
        except ValueError:
            published = None
    if not isinstance(published, datetime):
        published = utcnow()
    resolved_chat = chat_id
    if resolved_chat is None:
        resolved_chat = _attr(raw, "chat_id", default=None)
    if resolved_chat is None:
        chat = _attr(raw, "chat", default=None)
        resolved_chat = _attr(chat, "id", default=None)
    return {
        "id": message_id,
        "text": str(text),
        "date": as_utc(published),
        "chat_id": int(resolved_chat) if resolved_chat is not None else None,
    }


class Collector:
    """Long-running Telegram collector bound to one gateway instance."""

    def __init__(
        self,
        gateway: TelegramGateway,
        session_factory: async_sessionmaker[AsyncSession],
        processor: Any | None = None,
        *,
        settings: Settings | None = None,
        lock: SessionLock | None = None,
        worker_mode: str = "local",
        instance_id: str | None = None,
        event_callback: EventCallback | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
        idle_interval: float = 0.02,
        on_connected: Callable[[], None] | None = None,
    ) -> None:
        self.gateway = gateway
        self.session_factory = session_factory
        self.processor = processor
        self._settings = settings
        self._lock = lock
        self.worker_mode = worker_mode
        self.instance_id = instance_id or uuid.uuid4().hex[:12]
        self.event_callback = event_callback
        self._sleep = sleep or asyncio.sleep
        self._idle_interval = idle_interval
        self._on_connected = on_connected
        self._stop_event = asyncio.Event()
        self._started_at: datetime | None = None
        self._queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=1000)
        self._handler: Callable[[Any], Awaitable[None]] | None = None
        self._log_timestamp = utcnow()

    def _get_settings(self) -> Settings:
        return self._settings or get_settings()

    def request_stop(self) -> None:
        """Ask the loop to finish gracefully (safe from a signal handler)."""
        self._stop_event.set()

    async def _emit(self, event_type: str, payload: dict[str, Any]) -> None:
        try:
            await publish_event(event_type, payload)
        except Exception:
            pass
        if self.event_callback is not None:
            try:
                result = self.event_callback(event_type, payload)
                if inspect.isawaitable(result):
                    await result
            except Exception:
                logger.debug("Collector event callback failed")

    async def _log(
        self,
        session: AsyncSession,
        level: str,
        event: str,
        message: str,
        *,
        source_id: int | None = None,
        message_id: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        session.add(
            ParserLog(
                component="collector",
                level=level,
                event=event,
                message=message,
                source_id=source_id,
                message_id=message_id,
                details=details,
            )
        )

    def _load_processor(self) -> Any:
        if self.processor is None:
            from app.engines.parser.pipeline import MessageProcessor

            self.processor = MessageProcessor()
        return self.processor

    async def _find_source(self, session: AsyncSession, chat_id: int | None) -> Source | None:
        statement = (
            select(Source)
            .where(Source.status == "active", Source.deleted_at.is_(None))
            .order_by(Source.id.asc())
        )
        sources = list((await session.execute(statement)).scalars().all())
        if not sources:
            return None
        if chat_id is not None:
            for source in sources:
                if source.telegram_chat_id is not None and int(source.telegram_chat_id) == int(chat_id):
                    return source
            return None
        return None

    async def _ingest(self, item: dict[str, Any], *, is_history: bool) -> ProcessOutcome | None:
        """Persist a message idempotently and run it through the configured processor."""
        message_id = int(item["id"])
        chat_id = item.get("chat_id")
        async with self.session_factory() as session:
            source = await self._find_source(session, chat_id)
            if source is None:
                return None
            effective_chat_id = source.telegram_chat_id if source.telegram_chat_id is not None else int(chat_id or 0)
            existing = (
                await session.execute(
                    select(TelegramMessage).where(
                        TelegramMessage.telegram_chat_id == effective_chat_id,
                        TelegramMessage.telegram_message_id == message_id,
                    )
                )
            ).scalar_one_or_none()
            if existing is not None and existing.is_processed:
                return None
            if existing is None:
                existing = TelegramMessage(
                    source_id=source.id,
                    telegram_chat_id=effective_chat_id,
                    telegram_message_id=message_id,
                    text=item.get("text") or "",
                    published_at=as_utc(item["date"]) if isinstance(item.get("date"), datetime) else utcnow(),
                    message_url=f"https://t.me/{source.username}/{message_id}",
                    is_history=is_history,
                    is_processed=False,
                )
                session.add(existing)
                await session.commit()
            message_row_id = existing.id
            source_id = source.id
            published_at = as_utc(existing.published_at) if existing.published_at is not None else utcnow()

            outcome: ProcessOutcome = await self._load_processor().process(session, existing)

            async with self.session_factory() as state_session:
                state = await collector_state.record_message_processed(
                    state_session,
                    job_created=bool(outcome.created),
                    published_at=published_at,
                )
                state.last_import_at = utcnow()
                source_row = await state_session.get(Source, source_id)
                if source_row is not None:
                    if source_row.last_message_id is None or message_id > int(source_row.last_message_id):
                        source_row.last_message_id = message_id
                    if source_row.last_message_at is None or published_at > as_utc(source_row.last_message_at):
                        source_row.last_message_at = published_at
                    source_row.last_import_at = utcnow()
                    even_if_history = source_row
                    _ = even_if_history
                    await state_session.commit()
                else:
                    await state_session.commit()
            await self._emit(
                "collector.message",
                {
                    "source_id": source_id,
                    "message_id": message_row_id,
                    "job_id": outcome.job_id,
                    "created": bool(outcome.created),
                    "merged": bool(outcome.merged),
                    "matched": bool(outcome.matched),
                },
            )
            return outcome

    async def _handle_queued(self, item: dict[str, Any]) -> None:
        try:
            await self._ingest(item, is_history=False)
        except FloodWaitError:
            raise
        except Exception as exc:
            logger.warning("Collector failed to process message %s: %s", item.get("id"), type(exc).__name__)

    def _on_new_event(self, event_or_message: Any) -> None:
        """Gateway callback for real-time messages; must be cheap and non-blocking."""
        if self._stop_event.is_set():
            return
        normalized = _normalize_raw_message(event_or_message)
        if normalized is None:
            return
        try:
            self._queue.put_nowait(normalized)
        except asyncio.QueueFull:
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
            try:
                self._queue.put_nowait(normalized)
            except asyncio.QueueFull:
                logger.warning("Collector queue is full; message %s dropped", normalized["id"])

    async def _wait_flood(self, exc: FloodWaitError, context: str) -> None:
        seconds = max(1, int(getattr(exc, "seconds", 1) or 1))
        until = utcnow() + timedelta(seconds=seconds)
        async with self.session_factory() as session:
            await collector_state.mark_reconnecting(
                session, f"FloodWait ({context}): пауза {seconds} с", flood_wait_until=until
            )
            await session.commit()
        await self._emit("collector.status", {"status": "reconnecting", "flood_wait_until": until.isoformat()})
        await self._sleep(float(seconds))
        async with self.session_factory() as session:
            await collector_state.mark_running(session)
            await session.commit()

    async def _check_stop_requested(self) -> bool:
        if self._started_at is None:
            return False
        async with self.session_factory() as session:
            state = (
                await session.execute(select(CollectorState).where(CollectorState.id == 1))
            ).scalar_one_or_none()
            if state is None:
                return False
            return collector_state.is_stop_requested(state, self._started_at)

    def _entity_chat_id(self, entity: Any, fallback: int | None) -> int | None:
        value = _attr(entity, "id", default=fallback)
        try:
            return int(value) if value is not None else fallback
        except (TypeError, ValueError):
            return fallback

    async def _import_history(self, source_id: int, username: str, entity: Any, chat_id: int) -> None:
        settings = self._get_settings()
        async with self.session_factory() as session:
            source = await session.get(Source, source_id)
            days = int((source.initial_import_days if source else None) or settings.collector_initial_import_days or 7)
        cutoff = utcnow() - timedelta(days=max(1, days))
        async with self.session_factory() as session:
            source = await session.get(Source, source_id)
            imported = await self._import_history_once(source, username, entity, chat_id, cutoff)
            _ = imported
            if source is not None:
                source.history_loaded = True
                source.last_import_at = utcnow()
                await self._log(
                    session,
                    "info",
                    "history_loaded",
                    f"Импорт истории @{username} за {days} дн. завершён",
                    source_id=source_id,
                    details={"days": days},
                )
                await session.commit()

    async def _import_history_once(
        self, source: Source | None, username: str, entity: Any, chat_id: int, cutoff: datetime
    ) -> int:
        imported = 0
        attempts = 0
        while not self._stop_event.is_set():
            try:
                iterator = self.gateway.iter_messages(entity, limit=None, offset_date=cutoff, min_id=0)
                if inspect.isawaitable(iterator):
                    iterator = await iterator
                async for raw in iterator:
                    if self._stop_event.is_set():
                        break
                    normalized = _normalize_raw_message(raw, chat_id=chat_id)
                    if normalized is None:
                        continue
                    if normalized["date"] < cutoff:
                        continue
                    outcome = await self._ingest(normalized, is_history=True)
                    if outcome is not None:
                        imported += 1
                return imported
            except FloodWaitError as exc:
                attempts += 1
                await self._wait_flood(exc, "history")
                if attempts >= 5:
                    return imported
            except (TelegramConnectionError, TelegramGatewayError, ConnectionError, TimeoutError, OSError):
                raise
        return imported

    async def _sync_sources(self) -> int:
        """Check active sources and import history for sources whose history is not loaded yet."""
        imported_sources = 0
        async with self.session_factory() as session:
            rows = list(
                (
                    await session.execute(
                        select(Source).where(Source.status == "active", Source.deleted_at.is_(None))
                    )
                ).scalars().all()
            )
            snapshot = [
                (row.id, row.username, bool(row.history_loaded), row.telegram_chat_id, row.title)
                for row in rows
            ]
        for source_id, username, history_loaded, chat_id, _title in snapshot:
            if self._stop_event.is_set():
                break
            try:
                entity = await self.gateway.get_entity(chat_id if chat_id else f"@{username}")
            except FloodWaitError as exc:
                await self._wait_flood(exc, "get_entity")
                try:
                    entity = await self.gateway.get_entity(chat_id if chat_id else f"@{username}")
                except Exception:
                    continue
            except Exception as exc:
                async with self.session_factory() as session:
                    source = await session.get(Source, source_id)
                    if source is not None:
                        source.last_checked_at = utcnow()
                        source.last_error = f"Источник недоступен: {type(exc).__name__}"
                        source.status = "error"
                        await self._log(
                            session,
                            "warning",
                            "source_unreachable",
                            f"Источник @{username} недоступен: {type(exc).__name__}",
                            source_id=source_id,
                        )
                        await session.commit()
                continue
            resolved_chat_id = self._entity_chat_id(entity, chat_id)
            title = _attr(entity, "title", "first_name", default=None)
            broadcast = _attr(entity, "broadcast", default=False)
            megagroup = _attr(entity, "megagroup", default=False)
            participants = _attr(entity, "participants_count", default=None)
            source_type = "channel" if broadcast else "supergroup" if megagroup else "group" if participants else "unknown"
            async with self.session_factory() as session:
                source = await session.get(Source, source_id)
                if source is not None:
                    source.telegram_chat_id = resolved_chat_id
                    if title:
                        source.title = str(title)[:255]
                    source.source_type = source_type
                    source.last_checked_at = utcnow()
                    source.last_error = None
                    await session.commit()
            if history_loaded or resolved_chat_id is None:
                continue
            await self._import_history(source_id, username, entity, resolved_chat_id)
            imported_sources += 1
        return imported_sources

    async def _catch_up(self, *, after_reconnect: bool) -> None:
        """Fetch messages newer than each source's last processed id after a restart."""
        if not after_reconnect:
            return
        async with self.session_factory() as session:
            rows = list(
                (
                    await session.execute(
                        select(Source).where(
                            Source.status == "active",
                            Source.deleted_at.is_(None),
                            Source.history_loaded.is_(True),
                        )
                    )
                ).scalars().all()
            )
            snapshot = [
                (row.id, row.username, int(row.last_message_id or 0), row.telegram_chat_id)
                for row in rows
            ]
        for _source_id, username, last_message_id, chat_id in snapshot:
            if self._stop_event.is_set():
                return
            if last_message_id <= 0:
                continue
            try:
                entity = await self.gateway.get_entity(chat_id if chat_id else f"@{username}")
                attempts = 0
                while not self._stop_event.is_set():
                    try:
                        iterator = self.gateway.iter_messages(
                            entity, limit=None, offset_date=None, min_id=last_message_id
                        )
                        if inspect.isawaitable(iterator):
                            iterator = await iterator
                        async for raw in iterator:
                            if self._stop_event.is_set():
                                return
                            normalized = _normalize_raw_message(raw, chat_id=chat_id)
                            if normalized is None or normalized["id"] <= last_message_id:
                                continue
                            await self._ingest(normalized, is_history=False)
                        break
                    except FloodWaitError as exc:
                        attempts += 1
                        await self._wait_flood(exc, "catch_up")
                        if attempts >= 5:
                            break
            except Exception:
                logger.exception("Catch-up failed for @%s", username)

    async def _drain_queue(self, *, reconnect_after_flood: bool = False) -> bool:
        """Process all currently queued live messages. Returns True on FloodWait."""
        flooded = False
        while not self._stop_event.is_set():
            try:
                item = self._queue.get_nowait()
            except asyncio.QueueEmpty:
                return flooded
            try:
                await self._handle_queued(item)
            except FloodWaitError as exc:
                await self._wait_flood(exc, "live")
                # Retry the same message after the pause.
                try:
                    self._queue.put_nowait(item)
                except asyncio.QueueFull:
                    pass
                flooded = True
                return flooded
        return flooded

    async def _run_loop(self) -> None:
        settings = self._get_settings()
        base_delay = max(1.0, float(settings.collector_reconnect_delay_seconds))
        backoff = base_delay
        self._handler = self._on_new_event
        self.gateway.add_event_handler(self._handler)
        try:
            while not self._stop_event.is_set():
                if await self._check_stop_requested():
                    self._stop_event.set()
                    break
                try:
                    if not self.gateway.is_connected():
                        await self.gateway.connect()
                    me = await self.gateway.get_me()
                    async with self.session_factory() as session:
                        state = await collector_state.mark_running(session)
                        state.started_at = self._started_at or utcnow()
                        state.instance_id = self.instance_id
                        state.worker_mode = self.worker_mode
                        if me is not None:
                            raw_id = _attr(me, "id", default=None)
                            raw_username = _attr(me, "username", default=None)
                            try:
                                state.telegram_user_id = int(raw_id) if raw_id is not None else None
                            except (TypeError, ValueError):
                                pass
                            if raw_username:
                                state.telegram_username = str(raw_username).lstrip("@")
                        await session.commit()
                    await self._emit("collector.status", {"status": "running"})
                    await self._sync_sources()
                    await self._catch_up(after_reconnect=True)
                    backoff = base_delay
                    last_heartbeat = utcnow()
                    last_sync_check = utcnow()
                    if self._on_connected is not None:
                        self._on_connected()

                    while not self._stop_event.is_set():
                        if await self._check_stop_requested():
                            self._stop_event.set()
                            break
                        flooded = await self._drain_queue()
                        if flooded:
                            backoff = base_delay
                            last_heartbeat = utcnow()
                        now = utcnow()
                        if (now - last_heartbeat).total_seconds() >= 2.0:
                            last_heartbeat = now
                            async with self.session_factory() as session:
                                state = await collector_state.update_heartbeat(session)
                                state.instance_id = self.instance_id
                                state.worker_mode = self.worker_mode
                                await session.commit()
                        if (now - last_sync_check).total_seconds() >= 5.0:
                            last_sync_check = now
                            await self._sync_sources()
                        if self._queue.empty():
                            await self._sleep(self._idle_interval)
                except asyncio.CancelledError:
                    raise
                except FloodWaitError as exc:
                    await self._wait_flood(exc, "connect")
                except (TelegramConnectionError, TelegramGatewayError, ConnectionError, TimeoutError, OSError) as exc:
                    message = f"Соединение с Telegram потеряно: {type(exc).__name__}"
                    async with self.session_factory() as session:
                        await collector_state.mark_reconnecting(session, message)
                        await session.commit()
                    await self._emit("collector.status", {"status": "reconnecting", "error": message})
                    try:
                        if self.gateway.is_connected():
                            await self.gateway.disconnect()
                    except Exception:
                        pass
                    await self._sleep(backoff)
                    backoff = min(60.0, backoff * 2)
                except Exception as exc:
                    logger.exception("Unexpected collector error: %s", type(exc).__name__)
                    message = f"Ошибка Collector: {type(exc).__name__}"
                    async with self.session_factory() as session:
                        await collector_state.mark_reconnecting(session, message)
                        await session.commit()
                    await self._emit("collector.status", {"status": "reconnecting", "error": message})
                    await self._sleep(backoff)
                    backoff = min(60.0, backoff * 2)
        finally:
            self._stop_event.set()
            if self._handler is not None:
                try:
                    self.gateway.remove_event_handler(self._handler)
                except Exception:
                    pass
            try:
                if self.gateway.is_connected():
                    await self.gateway.disconnect()
            except Exception:
                pass

    async def _finish_stopped(self) -> None:
        try:
            async with self.session_factory() as session:
                state = await collector_state.mark_stopped(session)
                state.instance_id = None
                await session.commit()
        except Exception:
            pass
        await self._emit("collector.status", {"status": "stopped"})

    async def run(self, *, lock: SessionLock | None = None, acquire_lock: bool = True) -> None:
        """Run until stopped, managing the exclusive session lock and state transitions."""
        settings = self._get_settings()
        self._started_at = utcnow()
        active_lock = lock or self._lock
        owns_lock = False
        started = False
        try:
            if active_lock is None and acquire_lock:
                active_lock = SessionLock("jobagg", session_dir=settings.telegram_session_dir, settings=settings)
            if active_lock is not None and acquire_lock:
                await active_lock.acquire(self.instance_id)
                owns_lock = True
            async with self.session_factory() as session:
                state = await collector_state.mark_starting(session, self.instance_id, self.worker_mode)
                state.started_at = self._started_at
                await session.commit()
            started = True
            await self._run_loop()
        except SessionLockError as exc:
            async with self.session_factory() as session:
                await collector_state.mark_error(session, str(exc))
                await session.commit()
            await self._emit("collector.status", {"status": "error", "error": str(exc)})
            raise
        finally:
            if started:
                await self._finish_stopped()
            if owns_lock and active_lock is not None:
                try:
                    await active_lock.release()
                except Exception:
                    pass

    async def stop(self) -> None:
        """Request a graceful stop (used by tests and callers)."""
        self.request_stop()

    @classmethod
    async def create_from_credentials(
        cls,
        session_factory: async_sessionmaker[AsyncSession],
        credential: AuthorizedCredential,
        *,
        settings: Settings | None = None,
        gateway_factory: Callable[..., TelegramGateway] | None = None,
        processor: Any | None = None,
        **kwargs: Any,
    ) -> Collector:
        cfg = settings or get_settings()
        factory = gateway_factory
        if factory is None:
            from app.engines.telegram.client_factory import create_gateway

            factory = create_gateway
        session_path = session_file_for(credential.session_name, cfg)
        gateway = factory(credential.api_id, credential.api_hash, session_path)
        return cls(gateway, session_factory, processor=processor, settings=cfg, **kwargs)

    @classmethod
    async def from_database(
        cls,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        settings: Settings | None = None,
        gateway_factory: Callable[..., TelegramGateway] | None = None,
        processor: Any | None = None,
        **kwargs: Any,
    ) -> Collector | None:
        """Build a collector from stored authorized credentials, or mark auth_required."""
        cfg = settings or get_settings()
        async with session_factory() as session:
            credential = await load_authorized_credential(session, cfg)
            if credential is None:
                state = await collector_state.ensure_collector_state(session)
                message = "Telegram-аккаунт не авторизован. Подключите его в разделе «Настройки»."
                state.status = "auth_required"
                state.auth_state = "unauthorized"
                state.last_error = message
                state.last_error_at = utcnow()
                await session.commit()
                return None
        return await cls.create_from_credentials(
            session_factory,
            credential,
            settings=cfg,
            gateway_factory=gateway_factory,
            processor=processor,
            **kwargs,
        )


__all__ = ["Collector"]

