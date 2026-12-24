"""Encrypted Telegram login data and login flows (never stored in plaintext)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models._mixins import TimestampMixin
from app.db.types import UTCDateTime


class TelegramCredential(TimestampMixin, Base):
    """Single-row table with credentials encrypted by APP_ENCRYPTION_KEY."""

    __tablename__ = "telegram_credentials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    api_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    api_hash_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    session_name: Mapped[str] = mapped_column(String(80), nullable=False, default="jobagg")
    is_authorized: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    telegram_user_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    telegram_username: Mapped[str | None] = mapped_column(String(120), nullable=True)
    authorized_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_validated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class TelegramAuthFlow(TimestampMixin, Base):
    """Short-lived pending login: phone_code_hash + temporary session file name."""

    __tablename__ = "telegram_auth_flows"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    flow_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    phone_masked: Mapped[str | None] = mapped_column(String(32), nullable=True)
    phone_code_hash_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    session_file: Mapped[str | None] = mapped_column(String(255), nullable=True)
    stage: Mapped[str] = mapped_column(String(24), nullable=False, default="code_requested")
    # code_requested | password_requested | completed | failed | expired
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

