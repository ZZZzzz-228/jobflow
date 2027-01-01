"""Vacancies, publications linking jobs to Telegram messages, favorites."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models._mixins import SoftDeleteMixin, TimestampMixin
from app.db.types import JSONType, UTCDateTime


class Job(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_user_id_deleted_at_published_at", "user_id", "deleted_at", "published_at"),
        Index("ix_jobs_status_published_at", "status", "published_at"),
        Index("ix_jobs_profession", "profession"),
        Index("ix_jobs_salary_axis", "salary_axis_usd"),
        Index("ix_jobs_text_hash", "normalized_text_hash"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    profession: Mapped[str | None] = mapped_column(String(120), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    salary_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    salary_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    salary_currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    salary_raw: Mapped[str | None] = mapped_column(String(255), nullable=True)
    salary_period: Mapped[str | None] = mapped_column(String(16), nullable=True)  # hour | day | month | year | project
    salary_axis_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    employment_type: Mapped[str | None] = mapped_column(String(32), nullable=True)  # full_time | part_time | contract | freelance | internship
    work_format: Mapped[str | None] = mapped_column(String(32), nullable=True)  # remote | office | hybrid | unknown
    location: Mapped[str | None] = mapped_column(String(160), nullable=True)
    experience: Mapped[str | None] = mapped_column(String(80), nullable=True)
    skills: Mapped[list | None] = mapped_column(JSONType, nullable=True)
    contact: Mapped[str | None] = mapped_column(String(500), nullable=True)
    telegram_username: Mapped[str | None] = mapped_column(String(120), nullable=True)
    published_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, index=True)
    discovered_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, index=True)
    source_id: Mapped[int | None] = mapped_column(
        ForeignKey("sources.id", ondelete="SET NULL"), nullable=True, index=True
    )
    primary_message_id: Mapped[int | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL"), nullable=True, index=True
    )
    primary_publication_id: Mapped[int | None] = mapped_column(
        ForeignKey("job_sources.id", ondelete="SET NULL", use_alter=True, name="fk_jobs_primary_publication"),
        nullable=True,
    )
    original_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    original_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    normalized_text_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    matched_keywords: Mapped[list | None] = mapped_column(JSONType, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="new", index=True)
    # new | viewed | relevant | archived | rejected
    is_favorite: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    relevance_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    duplicates_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_duplicate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    publications: Mapped[list[JobSource]] = relationship(
        "JobSource",
        back_populates="job",
        cascade="all, delete-orphan",
        foreign_keys="JobSource.job_id",
    )
    favorites: Mapped[list[Favorite]] = relationship(
        "Favorite", back_populates="job", cascade="all, delete-orphan"
    )


class JobSource(TimestampMixin, Base):
    __tablename__ = "job_sources"
    __table_args__ = (
        UniqueConstraint("message_id", name="uq_job_sources_message_id"),
        Index("ix_job_sources_job_id", "job_id"),
        Index("ix_job_sources_chat_message", "telegram_chat_id", "telegram_message_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    message_id: Mapped[int | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL"), nullable=True
    )
    source_id: Mapped[int | None] = mapped_column(
        ForeignKey("sources.id", ondelete="SET NULL"), nullable=True
    )
    telegram_chat_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    telegram_message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    source_username: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    message_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    original_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    similarity: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)

    job: Mapped[Job] = relationship("Job", back_populates="publications", foreign_keys=[job_id])


class JobActivity(Base):
    __tablename__ = "job_activity"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True)
    opened_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    applied_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class HiddenJob(Base):
    """A viewer's choice to hide a shared job without changing the job itself."""

    __tablename__ = "hidden_jobs"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True)


class Favorite(TimestampMixin, Base):
    __tablename__ = "favorites"
    __table_args__ = (UniqueConstraint("user_id", "job_id", name="uq_favorites_user_id_job_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)

    job: Mapped[Job] = relationship("Job", back_populates="favorites")

