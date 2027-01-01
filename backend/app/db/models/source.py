"""Telegram sources, discovery queries and candidate communities."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models._mixins import SoftDeleteMixin, TimestampMixin
from app.db.types import JSONType, UTCDateTime


class SearchQuery(TimestampMixin, Base):
    __tablename__ = "search_queries"
    __table_args__ = (UniqueConstraint("user_id", "query", name="uq_search_queries_user_id_query"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    query: Mapped[str] = mapped_column(String(200), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_status: Mapped[str | None] = mapped_column(String(32), nullable=True)  # success | partial | error
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    results_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Source(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "sources"
    __table_args__ = (
        UniqueConstraint("user_id", "username", name="uq_sources_user_id_username"),
        UniqueConstraint("user_id", "telegram_chat_id", name="uq_sources_user_id_telegram_chat_id"),
        Index("ix_sources_user_id_status", "user_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    telegram_chat_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    username: Mapped[str] = mapped_column(String(120), nullable=False)  # normalized, lowercase, no @
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    link: Mapped[str | None] = mapped_column(String(500), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", index=True)
    # pending | active | paused | error | deleted (soft delete sets status=deleted + deleted_at)
    initial_import_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    last_message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    # Only an ordered history scan can advance this cursor. Live events can arrive out of order.
    last_scanned_id: Mapped[int | None] = mapped_column(BigInteger)
    last_message_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_import_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    messages_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    jobs_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    history_loaded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    messages: Mapped[list[TelegramMessage]] = relationship(  # noqa: F821
        "TelegramMessage", back_populates="source"
    )


class SourceCandidate(TimestampMixin, Base):
    __tablename__ = "source_candidates"
    __table_args__ = (
        UniqueConstraint("user_id", "username", name="uq_source_candidates_user_id_username"),
        Index("ix_source_candidates_user_id_status", "user_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    search_query_id: Mapped[int | None] = mapped_column(
        ForeignKey("search_queries.id", ondelete="SET NULL"), nullable=True
    )
    username: Mapped[str] = mapped_column(String(120), nullable=False)
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    link: Mapped[str | None] = mapped_column(String(500), nullable=True)
    community_type: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    inferred_topic: Mapped[str | None] = mapped_column(String(160), nullable=True)
    matched_query: Mapped[str | None] = mapped_column(String(200), nullable=True)
    origin: Mapped[str] = mapped_column(String(24), nullable=False, default="catalog")
    origin_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    participants_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    telegram_chat_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="new", index=True)
    # new | verified | rejected | added | unreachable
    validation_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    discovered_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    extra: Mapped[dict | None] = mapped_column(JSONType, nullable=True)

