"""Telegram source schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class SourceOut(ORMModel):
    id: int
    telegram_chat_id: int | None = None
    username: str
    title: str | None = None
    source_type: str = "unknown"
    link: str | None = None
    description: str | None = None
    status: str
    initial_import_days: int = 7
    last_message_id: int | None = None
    last_message_at: datetime | None = None
    last_import_at: datetime | None = None
    last_checked_at: datetime | None = None
    last_error: str | None = None
    messages_total: int = 0
    jobs_total: int = 0
    history_loaded: bool = False
    created_at: datetime
    updated_at: datetime


class SourceListOut(BaseModel):
    items: list[SourceOut]
    total: int


class SourceCreateIn(BaseModel):
    username: str | None = Field(default=None, max_length=255)
    link: str | None = Field(default=None, max_length=500)
    title: str | None = Field(default=None, max_length=255)
    initial_import_days: int | None = Field(default=None, ge=1, le=30)


class SourceUpdateIn(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    description: str | None = None
    initial_import_days: int | None = Field(default=None, ge=1, le=30)
    status: str | None = Field(default=None, pattern="^(pending|active|paused)$")


class SourceCheckOut(BaseModel):
    id: int
    status: str
    available: bool | None = None
    checked_at: datetime | None = None
    detail: str


class SourceMessageOut(ORMModel):
    id: int
    telegram_message_id: int
    text: str | None = None
    message_url: str | None = None
    published_at: datetime
    is_processed: bool = False
    is_matched: bool | None = None
    relevance_score: float | None = None


class SourceStatsOut(BaseModel):
    source: SourceOut
    messages_processed: int
    messages_unprocessed: int
    messages_matched: int
    jobs_count: int
    last_message_at: datetime | None = None
    last_import_at: datetime | None = None
    last_error: str | None = None
    status: str


def normalize_username(value: str | None, link: str | None = None) -> str:
    """Extract a normalized Telegram username from a username or t.me link."""
    raw = (value or "").strip()
    if not raw and link:
        raw = link.strip()
    raw = raw.replace("https://", "").replace("http://", "").strip()
    if raw.startswith("t.me/") or raw.startswith("telegram.me/"):
        raw = raw.split("/", 1)[1]
    raw = raw.split("?", 1)[0].split("#", 1)[0].strip("/")
    if raw.startswith("@"):
        raw = raw[1:]
    return raw.lower()


def is_valid_username(username: str) -> bool:
    return 5 <= len(username) <= 32 and all(c.isalnum() or c == "_" for c in username)

