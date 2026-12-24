"""Factory helpers for constructing the production Telegram gateway."""

from __future__ import annotations

from pathlib import Path

from app.engines.telegram.gateway import (
    FloodWaitError,
    PasswordHashInvalidError,
    PhoneCodeExpiredError,
    PhoneCodeInvalidError,
    SessionPasswordNeededError,
    TelegramConnectionError,
    TelegramGateway,
    TelegramGatewayError,
    TelethonGateway,
)


def create_gateway(api_id: int, api_hash: str, session_file: str | Path) -> TelegramGateway:
    """Create a Telethon gateway for a specific session file."""
    return TelethonGateway(api_id=api_id, api_hash=api_hash, session_file=session_file)


def create_telethon_gateway(
    api_id: int,
    api_hash: str,
    session_file: str | Path,
) -> TelethonGateway:
    """Create a Telethon gateway explicitly (used by worker and tests)."""
    return TelethonGateway(api_id=api_id, api_hash=api_hash, session_file=session_file)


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
    "create_gateway",
    "create_telethon_gateway",
]
