"""Job and publication schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.db.models import JobActivity
from app.schemas.common import ORMModel


class JobSourceOut(ORMModel):
    id: int
    source_id: int | None = None
    source_username: str | None = None
    source_title: str | None = None
    telegram_chat_id: int | None = None
    telegram_message_id: int | None = None
    message_url: str | None = None
    published_at: datetime | None = None
    original_text: str | None = None
    is_primary: bool = False
    similarity: float = 1.0


class JobOut(ORMModel):
    id: int
    opened_at: datetime | None = None
    applied_at: datetime | None = None
    title: str | None = None
    profession: str | None = None
    description: str | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_raw: str | None = None
    salary_period: str | None = None
    salary_axis_usd: float | None = None
    employment_type: str | None = None
    work_format: str | None = None
    location: str | None = None
    experience: str | None = None
    skills: list[str] | None = None
    contact: str | None = None
    telegram_username: str | None = None
    published_at: datetime
    discovered_at: datetime
    source_id: int | None = None
    original_url: str | None = None
    original_text: str | None = None
    matched_keywords: list[str] | None = None
    status: str
    is_favorite: bool = False
    relevance_score: float = 0.0
    duplicates_count: int = 0
    is_duplicate: bool = False
    created_at: datetime
    updated_at: datetime
    source_usernames: list[str] = Field(default_factory=list)
    publications_count: int = 0


class JobDetailOut(JobOut):
    publications: list[JobSourceOut] = Field(default_factory=list)


class JobUpdateIn(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    profession: str | None = Field(default=None, max_length=120)
    description: str | None = None
    salary_min: float | None = Field(default=None, ge=0)
    salary_max: float | None = Field(default=None, ge=0)
    salary_currency: str | None = Field(default=None, max_length=8)
    salary_raw: str | None = Field(default=None, max_length=255)
    salary_period: str | None = Field(default=None, max_length=16)
    salary_axis_usd: float | None = Field(default=None, ge=0)
    employment_type: str | None = Field(default=None, max_length=32)
    work_format: str | None = Field(default=None, max_length=32)
    location: str | None = Field(default=None, max_length=160)
    experience: str | None = Field(default=None, max_length=80)
    skills: list[str] | None = None
    contact: str | None = Field(default=None, max_length=500)
    telegram_username: str | None = Field(default=None, max_length=120)
    status: str | None = Field(default=None, pattern="^(new|viewed|relevant|archived|rejected)$")


class BulkDeleteIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)


class BulkDeleteOut(BaseModel):
    deleted: int
    ids: list[int]


class JobListOut(BaseModel):
    items: list[JobOut]
    total: int
    page: int
    page_size: int
    pages: int


def job_to_out(
    job: Any, publications: list[Any] | None = None, *,
    is_favorite: bool | None = None, activity: JobActivity | None = None,
) -> JobOut:
    """Serialize a Job ORM instance with derived publication fields."""
    pubs = publications if publications is not None else getattr(job, "publications", None) or []
    usernames: list[str] = []
    for pub in pubs:
        name = getattr(pub, "source_username", None)
        if name and name not in usernames:
            usernames.append(name)
    if not usernames and getattr(job, "source_id", None) is None:
        usernames = []
    primary = None
    for pub in pubs:
        if getattr(pub, "is_primary", False):
            primary = pub
            break
    if primary is None and pubs:
        primary = min(pubs, key=lambda item: (getattr(item, "published_at", None) is None, getattr(item, "published_at", None)))
    original_url = getattr(primary, "message_url", None) if primary is not None else None
    base = JobOut.model_validate(job)
    updates: dict[str, Any] = {
        "source_usernames": usernames,
        "publications_count": len(pubs),
        "original_url": original_url or base.original_url,
    }
    if is_favorite is not None:
        updates["is_favorite"] = is_favorite
    if activity is not None:
        updates.update(opened_at=activity.opened_at, applied_at=activity.applied_at)
    return base.model_copy(update=updates)


def job_to_detail(
    job: Any, publications: list[Any], *, is_favorite: bool | None = None, activity: JobActivity | None = None,
) -> JobDetailOut:
    base = job_to_out(job, publications, is_favorite=is_favorite, activity=activity)
    ordered = sorted(
        publications,
        key=lambda item: (not getattr(item, "is_primary", False), getattr(item, "published_at", None) or job.published_at),
    )
    return JobDetailOut(**base.model_dump(), publications=[JobSourceOut.model_validate(item) for item in ordered])

