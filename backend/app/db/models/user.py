"""User account and per-user settings."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models._mixins import SoftDeleteMixin, TimestampMixin
from app.db.types import UTCDateTime


class User(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    username: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="user")  # admin | user
    # pending | approved | rejected — self-registered users wait for an administrator.
    approval_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="approved", server_default="approved"
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    settings: Mapped[UserSettings] = relationship(
        "UserSettings", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )


class UserSettings(TimestampMixin, Base):
    __tablename__ = "user_settings"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    locale: Mapped[str] = mapped_column(String(10), nullable=False, default="ru")
    theme: Mapped[str] = mapped_column(String(16), nullable=False, default="system")  # light | dark | system
    default_currency: Mapped[str] = mapped_column(String(8), nullable=False, default="RUB")
    notifications_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    min_relevance_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    jobs_page_size: Mapped[int] = mapped_column(Integer, nullable=False, default=50)

    user: Mapped[User] = relationship("User", back_populates="settings")

