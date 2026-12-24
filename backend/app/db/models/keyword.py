"""Keyword rules grouped into named groups with priorities and match modes."""

from __future__ import annotations

from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models._mixins import TimestampMixin
from app.db.types import JSONType


class KeywordGroup(TimestampMixin, Base):
    __tablename__ = "keyword_groups"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_keyword_groups_user_id_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    match_mode: Mapped[str] = mapped_column(String(8), nullable=False, default="any")  # any=OR, all=AND
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    case_sensitive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    whole_word: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    keywords: Mapped[list[Keyword]] = relationship(
        "Keyword", back_populates="group", cascade="all, delete-orphan", order_by="Keyword.id"
    )


class Keyword(TimestampMixin, Base):
    __tablename__ = "keywords"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "group_id", "kind", "value", name="uq_keywords_user_group_kind_value"
        ),
        Index("ix_keywords_user_id_is_active", "user_id", "is_active"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    group_id: Mapped[int | None] = mapped_column(
        ForeignKey("keyword_groups.id", ondelete="SET NULL"), nullable=True, index=True
    )
    value: Mapped[str] = mapped_column(String(160), nullable=False)
    # kind: positive (basic keyword/phrase) | synonym (counts as positive) | negative (exclusion)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="positive")
    synonyms: Mapped[list | None] = mapped_column(JSONType, nullable=True)
    language: Mapped[str | None] = mapped_column(String(8), nullable=True)  # ru | en | None=any
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    matches_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    group: Mapped[KeywordGroup | None] = relationship("KeywordGroup", back_populates="keywords")

