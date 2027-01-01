"""Administrator endpoints: review self-registered users and manage site access."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import require_admin
from app.db.models import User
from app.db.session import get_session
from app.schemas.auth import AdminUserListOut, UserOut

router = APIRouter(prefix="/admin", tags=["admin"])

USER_STATUSES = {"pending", "approved", "rejected"}


async def _get_user(session: AsyncSession, user_id: int) -> User:
    target = (
        await session.execute(
            select(User)
            .where(User.id == user_id, User.deleted_at.is_(None))
            .options(selectinload(User.settings))
        )
    ).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    return target


def _ensure_manageable(admin: User, target: User) -> None:
    if target.id == admin.id or target.role == "admin":
        raise HTTPException(status_code=400, detail="Нельзя изменить учётную запись администратора")


@router.get("/users", response_model=AdminUserListOut)
async def list_users(
    status_filter: str | None = Query(None, alias="status", max_length=20),
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> AdminUserListOut:
    if status_filter and status_filter not in USER_STATUSES:
        raise HTTPException(status_code=422, detail="Неизвестный статус пользователя")
    conditions = [User.deleted_at.is_(None)]
    if status_filter:
        conditions.append(User.approval_status == status_filter)
    rows = (
        await session.execute(
            select(User)
            .where(*conditions)
            .options(selectinload(User.settings))
            .order_by(
                case((User.approval_status == "pending", 0), else_=1).asc(),
                User.created_at.desc(),
                User.id.desc(),
            )
        )
    ).scalars().all()
    pending = (
        await session.execute(
            select(func.count(User.id)).where(
                User.deleted_at.is_(None), User.approval_status == "pending"
            )
        )
    ).scalar_one()
    return AdminUserListOut(
        items=[UserOut.model_validate(row) for row in rows],
        total=len(rows),
        pending=int(pending),
    )


@router.post("/users/{user_id}/approve", response_model=UserOut)
async def approve_user(
    user_id: int,
    admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    target = await _get_user(session, user_id)
    _ensure_manageable(admin, target)
    if target.approval_status == "pending":
        raise HTTPException(409, "Пользователь должен подтвердить электронную почту.")
    target.approval_status = "approved"
    target.is_active = True
    await session.commit()
    await session.refresh(target, attribute_names=["settings"])
    return UserOut.model_validate(target)


@router.post("/users/{user_id}/reject", response_model=UserOut)
async def reject_user(
    user_id: int,
    admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    target = await _get_user(session, user_id)
    _ensure_manageable(admin, target)
    target.approval_status = "rejected"
    target.is_active = False
    await session.commit()
    await session.refresh(target, attribute_names=["settings"])
    return UserOut.model_validate(target)
