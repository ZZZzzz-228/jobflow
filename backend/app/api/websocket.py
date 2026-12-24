"""Authenticated WebSocket endpoint for real-time job and collector updates."""

from __future__ import annotations

import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.logging import get_logger
from app.core.security import TokenError, decode_token
from app.services.ws_manager import manager

logger = get_logger(__name__)
ws_router = APIRouter()

POLICY_VIOLATION = 1008
UNAUTHORIZED = 4401


def _extract_token(websocket: WebSocket) -> str | None:
    token = websocket.query_params.get("token")
    if token:
        return token.strip()
    header = websocket.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return None


@ws_router.websocket("/api/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    token = _extract_token(websocket)
    if not token:
        await websocket.close(code=UNAUTHORIZED, reason="Требуется токен")
        return
    try:
        payload = decode_token(token, expected_type="access")
    except TokenError:
        await websocket.close(code=UNAUTHORIZED, reason="Недействительный токен")
        return
    await manager.connect(websocket)
    await websocket.send_text(
        json.dumps({"type": "connected", "data": {"user_id": payload.get("sub")}, "ts": payload.get("iat")})
    )
    try:
        while True:
            message = await websocket.receive_text()
            if message.strip().lower() == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.debug("WebSocket closed unexpectedly: %s", type(exc).__name__)
    finally:
        await manager.disconnect(websocket)

