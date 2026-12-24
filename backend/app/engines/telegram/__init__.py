"""Telegram collector, authorization and gateway abstractions."""

from app.engines.telegram.auth_service import TelegramAuthService
from app.engines.telegram.collector import Collector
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
from app.engines.telegram.lock import SessionLock, SessionLockError

__all__ = [
    "Collector",
    "FloodWaitError",
    "PasswordHashInvalidError",
    "PhoneCodeExpiredError",
    "PhoneCodeInvalidError",
    "SessionLock",
    "SessionLockError",
    "SessionPasswordNeededError",
    "TelegramAuthService",
    "TelegramConnectionError",
    "TelegramGateway",
    "TelegramGatewayError",
    "TelethonGateway",
]
