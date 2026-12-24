"""WebSocket connection registry and cross-process event publishing."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime
from typing import Any

from fastapi import WebSocket

from app.core.config import get_settings

logger = logging.getLogger(__name__)
REDIS_EVENTS_CHANNEL = "jobagg:events"


class ConnectionManager:
    """Keeps live WebSocket connections of the current API process."""

    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections.add(websocket)

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._connections.discard(websocket)

    @property
    def active_count(self) -> int:
        return len(self._connections)

    async def broadcast_json(self, payload: dict[str, Any]) -> None:
        encoded = json.dumps(payload, ensure_ascii=False, default=str)
        async with self._lock:
            targets = list(self._connections)
        stale: list[WebSocket] = []
        for connection in targets:
            try:
                await connection.send_text(encoded)
            except Exception:
                stale.append(connection)
        if stale:
            async with self._lock:
                for connection in stale:
                    self._connections.discard(connection)


manager = ConnectionManager()


def make_event(event_type: str, data: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": event_type,
        "data": data,
        "ts": datetime.now(UTC).isoformat(),
    }


async def publish_event(event_type: str, data: dict[str, Any]) -> None:
    """Broadcast an event to API clients.

    With REDIS_URL configured the event is published to a Redis channel so that
    the API process owning WebSockets (and the background listener) fans it out.
    Without Redis the event is broadcast in-process directly.
    """
    payload = make_event(event_type, data)
    settings = get_settings()
    if settings.redis_enabled:
        try:
            import redis.asyncio as aioredis

            client = aioredis.from_url(settings.redis_url, decode_responses=True)
            try:
                await client.publish(REDIS_EVENTS_CHANNEL, json.dumps(payload, ensure_ascii=False, default=str))
            finally:
                await client.aclose()
            return
        except Exception as exc:  # fall back to in-process delivery
            logger.warning("Redis publish failed, broadcasting locally: %s", exc)
    await manager.broadcast_json(payload)


async def redis_event_listener(stop_event: asyncio.Event | None = None) -> None:
    """Subscribe to Redis events and forward them to local WebSockets."""
    settings = get_settings()
    if not settings.redis_enabled:
        return
    import redis.asyncio as aioredis

    while stop_event is None or not stop_event.is_set():
        client = aioredis.from_url(settings.redis_url, decode_responses=True)
        pubsub = client.pubsub()
        try:
            await pubsub.subscribe(REDIS_EVENTS_CHANNEL)
            while stop_event is None or not stop_event.is_set():
                message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if message and message.get("type") == "message":
                    try:
                        payload = json.loads(message["data"])
                    except (TypeError, ValueError):
                        continue
                    await manager.broadcast_json(payload)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Redis event listener error: %s", exc)
            await asyncio.sleep(2)
        finally:
            try:
                await pubsub.unsubscribe(REDIS_EVENTS_CHANNEL)
                await pubsub.aclose()
                await client.aclose()
            except Exception:
                pass

