"""Keyword groups and keyword rules schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import ORMModel

KeywordKind = Literal["positive", "synonym", "negative"]
MatchMode = Literal["any", "all"]


class KeywordOut(ORMModel):
    id: int
    group_id: int | None = None
    value: str
    kind: str
    synonyms: list[str] | None = None
    language: str | None = None
    is_active: bool
    priority: int
    weight: float
    matches_count: int
    created_at: datetime
    updated_at: datetime


class KeywordGroupOut(ORMModel):
    id: int
    name: str
    description: str | None = None
    match_mode: str
    priority: int
    is_active: bool
    case_sensitive: bool
    whole_word: bool
    keywords: list[KeywordOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class KeywordGroupCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    match_mode: MatchMode = "any"
    priority: int = Field(default=100, ge=0, le=10_000)
    is_active: bool = True
    case_sensitive: bool = False
    whole_word: bool = False

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Название группы не может быть пустым")
        return cleaned


class KeywordGroupUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    match_mode: MatchMode | None = None
    priority: int | None = Field(default=None, ge=0, le=10_000)
    is_active: bool | None = None
    case_sensitive: bool | None = None
    whole_word: bool | None = None


class KeywordCreateIn(BaseModel):
    value: str = Field(min_length=1, max_length=160)
    kind: KeywordKind = "positive"
    group_id: int | None = None
    synonyms: list[str] | None = Field(default=None, max_length=50)
    language: str | None = Field(default=None, pattern="^(ru|en)$")
    is_active: bool = True
    priority: int = Field(default=100, ge=0, le=10_000)
    weight: float = Field(default=1.0, gt=0, le=10)

    @field_validator("value")
    @classmethod
    def _clean_value(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Ключевое слово не может быть пустым")
        return cleaned

    @field_validator("synonyms")
    @classmethod
    def _clean_synonyms(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned = [" ".join(item.split()) for item in value if item and item.strip()]
        unique: list[str] = []
        for item in cleaned:
            if item not in unique:
                unique.append(item)
        return unique or None


class KeywordUpdateIn(BaseModel):
    value: str | None = Field(default=None, min_length=1, max_length=160)
    kind: KeywordKind | None = None
    group_id: int | None = None
    synonyms: list[str] | None = Field(default=None, max_length=50)
    language: str | None = Field(default=None, pattern="^(ru|en)$")
    is_active: bool | None = None
    priority: int | None = Field(default=None, ge=0, le=10_000)
    weight: float | None = Field(default=None, gt=0, le=10)


class KeywordTestIn(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)
    group_id: int | None = None


class GroupMatchOut(BaseModel):
    group_id: int | None = None
    group_name: str
    matched: bool
    excluded: bool
    matched_terms: list[str] = Field(default_factory=list)
    excluded_terms: list[str] = Field(default_factory=list)
    score: float = 0.0


class KeywordTestOut(BaseModel):
    matched: bool
    excluded: bool
    matched_terms: list[str] = Field(default_factory=list)
    excluded_terms: list[str] = Field(default_factory=list)
    relevance_score: float = 0.0
    groups: list[GroupMatchOut] = Field(default_factory=list)
    used_fallback_no_rules: bool = False

