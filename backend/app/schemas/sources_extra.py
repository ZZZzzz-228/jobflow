"""Discovery, favorites and pagination helpers (kept separate to keep modules small)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class DiscoveredCandidateOut(ORMModel):
    username: str
    title: str | None = None
    link: str | None = None
    community_type: str = "unknown"
    description: str | None = None
    inferred_topic: str | None = None
    matched_query: str | None = None
    origin: str = "catalog"


class DiscoveryCandidateOut(ORMModel):
    id: int
    username: str
    title: str | None = None
    link: str | None = None
    community_type: str = "unknown"
    description: str | None = None
    inferred_topic: str | None = None
    matched_query: str | None = None
    origin: str = "catalog"
    origin_url: str | None = None
    participants_count: int | None = None
    telegram_chat_id: int | None = None
    status: str
    validation_error: str | None = None
    discovered_at: datetime | None = None
    last_checked_at: datetime | None = None
    created_at: datetime


class DiscoveryCandidateListOut(BaseModel):
    items: list[DiscoveryCandidateOut]
    total: int
    page: int
    page_size: int
    pages: int


class SearchQueryOut(ORMModel):
    id: int
    query: str
    is_active: bool
    last_run_at: datetime | None = None
    last_status: str | None = None
    last_error: str | None = None
    results_count: int = 0
    created_at: datetime
    updated_at: datetime


class SearchQueryCreateIn(BaseModel):
    query: str = Field(min_length=1, max_length=200)
    is_active: bool = True

    @staticmethod
    def _strip(value: str) -> str:
        return " ".join(value.split())

    def clean_query(self) -> str:
        return self._strip(self.query)


class SearchQueryUpdateIn(BaseModel):
    query: str | None = Field(default=None, min_length=1, max_length=200)
    is_active: bool | None = None


class DiscoverySearchIn(BaseModel):
    query: str | None = Field(default=None, min_length=1, max_length=200)
    query_id: int | None = None
    limit: int | None = Field(default=None, ge=1, le=500)


class DiscoverySearchOut(BaseModel):
    query: str
    query_id: int | None = None
    discovered: int
    updated: int
    candidates: list[DiscoveryCandidateOut] = Field(default_factory=list)
    status: str = "success"
    error: str | None = None


class CandidateVerifyOut(BaseModel):
    id: int
    username: str
    status: str
    available: bool | None = None
    detail: str | None = None
    title: str | None = None
    participants_count: int | None = None
    community_type: str | None = None

