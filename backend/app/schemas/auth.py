"""Authentication and user settings schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    username: str | None = Field(default=None, max_length=80)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshIn(BaseModel):
    refresh_token: str


class SettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    timezone: str = "UTC"
    locale: str = "ru"
    theme: str = "system"
    default_currency: str = "RUB"
    notifications_enabled: bool = True
    min_relevance_score: float = 0.0
    jobs_page_size: int = 50


class SettingsUpdateIn(BaseModel):
    timezone: str | None = Field(default=None, max_length=64)
    locale: str | None = Field(default=None, max_length=10)
    theme: str | None = Field(default=None, pattern="^(light|dark|system)$")
    default_currency: str | None = Field(default=None, max_length=8)
    notifications_enabled: bool | None = None
    min_relevance_score: float | None = Field(default=None, ge=0.0, le=1.0)
    jobs_page_size: int | None = Field(default=None, ge=10, le=200)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str | None
    provider: str | None = None
    username: str
    role: str
    approval_status: str = "approved"
    is_active: bool
    created_at: datetime
    settings: SettingsOut | None = None


class RegisterOut(BaseModel):
    challenge_id: str
    expires_in: int
    resend_after: int


class ChallengeIn(BaseModel):
    challenge_id: str = Field(min_length=32, max_length=64)


class VerifyEmailIn(ChallengeIn):
    code: str = Field(pattern=r"^[0-9]{6}$")


class OidcIn(BaseModel):
    code: str = Field(min_length=1, max_length=4096)
    state: str = Field(min_length=32, max_length=128, pattern=r"^[a-zA-Z0-9_-]+$")


class AdminUserListOut(BaseModel):
    items: list[UserOut]
    total: int
    pending: int


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class ProfileUpdateIn(BaseModel):
    username: str | None = Field(default=None, min_length=1, max_length=80)
    settings: SettingsUpdateIn | None = None

    @field_validator("username")
    @classmethod
    def _strip_username(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Имя пользователя не может быть пустым")
        return stripped

