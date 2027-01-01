"""Raw Telegram messages and processing logs."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models._mixins import TimestampMixin
from app.db.types import JSONType, UTCDateTime


class TelegramMessage(TimestampMixin, Base):
    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint("telegram_chat_id", "telegram_message_id", name="uq_messages_chat_message"),
        Index("ix_messages_source_id_published_at", "source_id", "published_at"),
        Index("ix_messages_processed", "is_processed", "published_at"),
        Index("ix_messages_pending", "is_processed", "attempts", "retry_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int | None] = mapped_column(
        ForeignKey("sources.id", ondelete="SET NULL"), nullable=True, index=True
    )
    telegram_chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    telegram_message_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sender_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    sender_username: Mapped[str | None] = mapped_column(String(120), nullable=True)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    text_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    normalized_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    message_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    published_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, index=True)
    edited_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    is_processed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    retry_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    is_matched: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    relevance_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    matched_keywords: Mapped[list | None] = mapped_column(JSONType, nullable=True)
    is_history: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    source: Mapped[Source | None] = relationship("Source", back_populates="messages")  # noqa: F821


class ParserLog(TimestampMixin, Base):
    __tablename__ = "parser_logs"
    __table_args__ = (
        Index("ix_parser_logs_component_level_created_at", "component", "level", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    component: Mapped[str] = mapped_column(String(40), nullable=False, default="parser")
    level: Mapped[str] = mapped_column(String(16), nullable=False, default="info")  # debug | info | warning | error
    event: Mapped[str] = mapped_column(String(80), nullable=False)
    message_id: Mapped[int | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL"), nullable=True, index=True
    )
    job_id: Mapped[int | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    source_id: Mapped[int | None] = mapped_column(
        ForeignKey("sources.id", ondelete="SET NULL"), nullable=True
    )
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    details: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)


class CollectorState(TimestampMixin, Base):
    __tablename__ = "collector_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="stopped")
    # stopped | starting | running | reconnecting | stopping | error | auth_required
    instance_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    worker_mode: Mapped[str | None] = mapped_column(String(16), nullable=True)  # local | docker
    telegram_user_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    telegram_username: Mapped[str | None] = mapped_column(String(120), nullable=True)
    telegram_phone_masked: Mapped[str | None] = mapped_column(String(32), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_message_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_import_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_error_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    messages_processed: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    jobs_found: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    messages_today: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    today_date: Mapped[str | None] = mapped_column(String(10), nullable=True)  # YYYY-MM-DD in UTC
    active_sources: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    queue_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    stop_requested_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    flood_wait_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    auth_state: Mapped[str] = mapped_column(String(24), nullable=False, default="unauthorized")
    # unauthorized | code_requested | password_requested | authorized
    auth_phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    auth_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_reconnect_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

