"""Shared, stable data contracts between engines, API and worker.

Owned by the project integrator. Workers implement against these shapes and
must not change field names or semantics without updating this file and the
dependent modules.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

KeywordKind = Literal["positive", "synonym", "negative"]
MatchMode = Literal["any", "all"]


@dataclass(frozen=True)
class KeywordRule:
    """One flattened keyword rule with its group context."""

    value: str
    kind: KeywordKind = "positive"
    synonyms: tuple[str, ...] = ()
    language: str | None = None
    id: int | None = None
    group_id: int | None = None
    group_name: str = "Без группы"
    group_match_mode: MatchMode = "any"
    group_priority: int = 100
    group_is_active: bool = True
    case_sensitive: bool = False
    whole_word: bool = False
    is_active: bool = True
    weight: float = 1.0
    priority: int = 100


@dataclass(frozen=True)
class GroupMatch:
    """Result of evaluating a single keyword group against a text."""

    group_id: int | None
    group_name: str
    matched: bool
    excluded: bool
    matched_terms: tuple[str, ...] = ()
    excluded_terms: tuple[str, ...] = ()
    score: float = 0.0


@dataclass(frozen=True)
class KeywordMatchResult:
    """Aggregated result returned by app.engines.keywords.matcher.match_keywords."""

    matched: bool
    excluded: bool = False
    matched_terms: tuple[str, ...] = ()
    excluded_terms: tuple[str, ...] = ()
    relevance_score: float = 0.0
    groups: tuple[GroupMatch, ...] = ()
    used_fallback_no_rules: bool = False


@dataclass(frozen=True)
class ParsedJob:
    """Structured vacancy extracted from a message. Missing data stays None."""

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
    skills: tuple[str, ...] = ()
    contact: str | None = None
    telegram_username: str | None = None
    matched_keywords: tuple[str, ...] = ()
    relevance_score: float = 0.0
    normalized_text: str = ""
    text_hash: str = ""


@dataclass(frozen=True)
class ProcessOutcome:
    """Result of running a Telegram message through the parser/dedup pipeline."""

    message_id: int | None = None
    job_id: int | None = None
    created: bool = False
    merged: bool = False
    matched: bool = False
    excluded: bool = False
    reason: str | None = None
    relevance_score: float = 0.0


@dataclass(frozen=True)
class DiscoveredCandidate:
    """Public Telegram community discovered by a discovery source."""

    username: str
    title: str | None = None
    link: str | None = None
    community_type: str = "unknown"
    description: str | None = None
    inferred_topic: str | None = None
    participants_count: int | None = None
    origin: str = "catalog"
    origin_url: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AuthStep:
    """Progress of an interactive Telegram login flow."""

    flow_id: str | None
    stage: Literal["code_requested", "password_requested", "completed"]
    phone_masked: str | None = None
    message: str | None = None


class TelegramAuthError(Exception):
    """User-facing Telegram authorization error."""

    def __init__(self, message: str, *, stage: str | None = None) -> None:
        super().__init__(message)
        self.stage = stage

