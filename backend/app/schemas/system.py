"""Statistics, monitoring, parser control and Telegram auth schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DayCount(BaseModel):
    date: str
    count: int


class ProfessionCount(BaseModel):
    profession: str
    count: int


class SalaryBucket(BaseModel):
    bucket: str
    bucket_label: str
    count: int


class SourceActivity(BaseModel):
    source_id: int
    username: str
    title: str | None = None
    status: str
    messages_total: int = 0
    jobs_total: int = 0
    last_message_at: datetime | None = None


class StatisticsOut(BaseModel):
    total_jobs: int
    new_jobs: int
    unique_jobs_count: int
    duplicates_count: int
    jobs_today: int
    sources_total: int
    sources_active: int
    active_parsers: int
    days: int
    generated_at: datetime
    jobs_by_day: list[DayCount]
    top_professions: list[ProfessionCount]
    salary_distribution: list[SalaryBucket]
    source_activity: list[SourceActivity]
    new_publications: int
    publications_total: int


class QueueStatusOut(BaseModel):
    enabled: bool
    size: int | None = None
    pending: int = 0
    failed: int = 0
    lag_seconds: int = 0


class BackendStatusOut(BaseModel):
    status: str
    version: str
    database: str
    redis: str


class CollectorStatusOut(BaseModel):
    status: str = "stopped"
    instance_id: str | None = None
    worker_mode: str | None = None
    telegram_username: str | None = None
    telegram_phone_masked: str | None = None
    started_at: datetime | None = None
    last_heartbeat_at: datetime | None = None
    last_message_at: datetime | None = None
    last_import_at: datetime | None = None
    last_error_at: datetime | None = None
    last_error: str | None = None
    messages_processed: int = 0
    jobs_found: int = 0
    messages_today: int = 0
    active_sources: int = 0
    queue_size: int = 0
    stop_requested_at: datetime | None = None
    flood_wait_until: datetime | None = None
    auth_state: str = "unauthorized"
    last_reconnect_at: datetime | None = None
    is_stale: bool = False


class ParserLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    component: str
    level: str
    event: str
    message_id: int | None = None
    job_id: int | None = None
    source_id: int | None = None
    message: str | None = None
    details: dict[str, Any] | None = None
    duration_ms: float | None = None
    created_at: datetime


class ParserStatusOut(BaseModel):
    collector: CollectorStatusOut
    queue: QueueStatusOut
    backend: BackendStatusOut
    last_import_at: datetime | None = None
    errors_recent: list[ParserLogOut] = Field(default_factory=list)
    hints: list[str] = Field(default_factory=list)


class ParserActionOut(BaseModel):
    status: str
    message: str
    enqueued: bool | None = None
    command: str | None = None


class TelegramCredentialsIn(BaseModel):
    api_id: int | None = Field(default=None, gt=0, le=2_147_483_647)
    api_hash: str | None = Field(default=None, min_length=8, max_length=256)
    phone: str = Field(min_length=5, max_length=32)

    @field_validator("api_hash", "phone")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Поле не может быть пустым")
        return cleaned


class TelegramCodeIn(BaseModel):
    flow_id: str = Field(min_length=1, max_length=64)
    code: str = Field(min_length=1, max_length=16)


class TelegramPasswordIn(BaseModel):
    flow_id: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class TelegramAuthStepOut(BaseModel):
    flow_id: str | None = None
    stage: str
    phone_masked: str | None = None
    message: str | None = None


class TelegramQRStartOut(BaseModel):
    flow_id: str
    image: str


class TelegramQRCheckIn(BaseModel):
    flow_id: str = Field(min_length=1, max_length=64)


class TelegramAuthStatusOut(BaseModel):
    app_configured: bool = False
    auto_collect: bool = False
    paused: bool = False
    is_authorized: bool = False
    auth_state: str = "unauthorized"
    phone_masked: str | None = None
    telegram_username: str | None = None
    telegram_user_id: int | None = None
    authorized_at: datetime | None = None
    collector_status: str = "stopped"
    active_sources: int = 0
    pending_flow_id: str | None = None
    pending_stage: str | None = None


class HealthOut(BaseModel):
    status: str
    version: str
    database: str
    redis: str

