"""Registration, login, token refresh and profile endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import auth_rate_limit, get_current_user
from app.core.config import get_settings
from app.core.security import TokenError, create_token, decode_token, hash_password, verify_password
from app.core.time import utcnow
from app.db.models import User, UserSettings
from app.db.session import get_session
from app.schemas.auth import (
    LoginIn,
    ProfileUpdateIn,
    RefreshIn,
    RegisterIn,
    RegisterOut,
    SettingsOut,
    SettingsUpdateIn,
    TokenOut,
    UserOut,
)

router = APIRouter(prefix="/auth", tags=["auth"])
settings_router = APIRouter(prefix="/settings", tags=["settings"])


def _issue_tokens(user: User) -> TokenOut:
    settings = get_settings()
    return TokenOut(
        access_token=create_token(user.id, "access", extra={"role": user.role}),
        refresh_token=create_token(user.id, "refresh"),
        expires_in=settings.jwt_access_ttl_minutes * 60,
        user=UserOut.model_validate(user),
    )


async def _load_user(session: AsyncSession, user_id: int) -> User:
    result = await session.execute(
        select(User).where(User.id == user_id).options(selectinload(User.settings))
    )
    user = result.scalar_one_or_none()
    if user is None or user.deleted_at is not None:
        raise HTTPException(status_code=401, detail="Пользователь не найден или отключён")
    if user.approval_status != "approved":
        raise HTTPException(status_code=403, detail=_approval_block_detail(user.approval_status))
    if not user.is_active:
        raise HTTPException(status_code=401, detail="Пользователь не найден или отключён")
    return user


def _approval_block_detail(value: str) -> str:
    if value == "pending":
        return "Учётная запись ожидает одобрения администратора"
    return "Доступ к сайту отклонён администратором"


@router.post("/register", response_model=RegisterOut, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterIn,
    _: None = Depends(auth_rate_limit),
    session: AsyncSession = Depends(get_session),
) -> RegisterOut:
    email = payload.email.strip().lower()
    duplicate = (await session.execute(select(User.id).where(User.email == email))).scalar_one_or_none()
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="Пользователь с таким email уже существует")
    username = (payload.username or email.split("@", 1)[0]).strip()[:80] or "user"
    user = User(
        email=email,
        username=username,
        password_hash=hash_password(payload.password),
        role="user",
        approval_status="pending",
        is_active=True,
    )
    user.settings = UserSettings()
    session.add(user)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Пользователь с таким email уже существует") from exc
    await session.refresh(user, attribute_names=["settings"])
    return RegisterOut(
        detail="Заявка на регистрацию отправлена. Доступ откроется после одобрения администратором.",
        approval_status=user.approval_status,
        user=UserOut.model_validate(user),
    )


@router.post("/login", response_model=TokenOut)
async def login(
    payload: LoginIn,
    _: None = Depends(auth_rate_limit),
    session: AsyncSession = Depends(get_session),
) -> TokenOut:
    email = payload.email.strip().lower()
    result = await session.execute(
        select(User).where(User.email == email).options(selectinload(User.settings))
    )
    user = result.scalar_one_or_none()
    if user is None or user.deleted_at is not None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Неверный email или пароль")
    if user.approval_status != "approved":
        raise HTTPException(status_code=403, detail=_approval_block_detail(user.approval_status))
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Учётная запись отключена")
    user.last_login_at = utcnow()
    await session.commit()
    return _issue_tokens(user)


@router.post("/refresh", response_model=TokenOut)
async def refresh(
    payload: RefreshIn,
    _: None = Depends(auth_rate_limit),
    session: AsyncSession = Depends(get_session),
) -> TokenOut:
    try:
        decoded = decode_token(payload.refresh_token, expected_type="refresh")
    except TokenError as exc:
        raise HTTPException(status_code=401, detail="Недействительный refresh-токен") from exc
    try:
        user_id = int(decoded["sub"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="Недействительный refresh-токен") from exc
    user = await _load_user(session, user_id)
    return _issue_tokens(user)


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(user)


@router.patch("/me", response_model=UserOut)
async def update_me(
    payload: ProfileUpdateIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    if payload.username is not None:
        user.username = payload.username[:80]
    if payload.settings is not None:
        if user.settings is None:
            user.settings = UserSettings(user_id=user.id)
            session.add(user.settings)
        for field, value in payload.settings.model_dump(exclude_unset=True).items():
            if value is not None:
                setattr(user.settings, field, value)
    await session.commit()
    refreshed = await _load_user(session, user.id)
    return UserOut.model_validate(refreshed)


@router.get("/settings", response_model=SettingsOut, tags=["settings"])
async def get_settings_endpoint(user: User = Depends(get_current_user)) -> SettingsOut:
    if user.settings is None:
        return SettingsOut()
    return SettingsOut.model_validate(user.settings)


@router.patch("/settings", response_model=SettingsOut, tags=["settings"])
async def patch_settings_endpoint(
    payload: SettingsUpdateIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> SettingsOut:
    if user.settings is None:
        user.settings = UserSettings(user_id=user.id)
        session.add(user.settings)
    for field, value in payload.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(user.settings, field, value)
    await session.commit()
    await session.refresh(user.settings)
    return SettingsOut.model_validate(user.settings)


@settings_router.get("", response_model=SettingsOut)
async def get_user_settings(user: User = Depends(get_current_user)) -> SettingsOut:
    if user.settings is None:
        return SettingsOut()
    return SettingsOut.model_validate(user.settings)


@settings_router.patch("", response_model=SettingsOut)
async def update_user_settings(
    payload: SettingsUpdateIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> SettingsOut:
    return await patch_settings_endpoint(payload, user, session)

