"""Custom column types shared by SQLite (dev/tests) and PostgreSQL (production)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, TypeDecorator
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Dialect
from sqlalchemy.types import JSON


class UTCDateTime(TypeDecorator[datetime]):
    """Timezone-aware UTC datetime that also behaves on SQLite.

    Values are stored as UTC. SQLite has no native timezone support, so naive
    timestamps read back from SQLite are tagged as UTC; on PostgreSQL the
    column is a timestamptz and returns aware datetime objects directly.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        value = value.astimezone(UTC)
        if dialect.name == "sqlite":
            return value.replace(tzinfo=None)
        return value

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


# JSON column that becomes JSONB on PostgreSQL and plain JSON (text) on SQLite.
JSONType: Any = JSON().with_variant(JSONB(), "postgresql")

