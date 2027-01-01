"""Collector control, parser monitoring and Telegram account authorization endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import __version__
from app.api.deps import auth_rate_limit, require_admin
from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.time import utcnow
from app.db.models import CollectorState, ParserLog, Source, TelegramAuthFlow, TelegramCredential
from app.db.session import get_session, get_session_factory
from app.engines.parser.queue import queue_stats, requeue_failed
from app.schemas.common import MessageOut
from app.schemas.system import (
    BackendStatusOut,
    CollectorStatusOut,
    HealthOut,
    ParserActionOut,
    ParserLogOut,
    ParserStatusOut,
    QueueStatusOut,
    TelegramAuthStatusOut,
    TelegramAuthStepOut,
    TelegramCodeIn,
    TelegramCredentialsIn,
    TelegramPasswordIn,
    TelegramQRCheckIn,
    TelegramQRStartOut,
)
from app.services import runtime
from app.services.state import ensure_collector_state

logger = get_logger(__name__)

router = APIRouter(tags=["parser", "telegram"])

LOCAL_COLLECTOR_COMMAND = "python -m app.worker.local_collector"


def _mask_phone(value: str | None) -> str | None:
    if not value:
        return None
    digits = "".join(ch for ch in value if ch.isdigit())
    if len(digits) < 6:
        return "***"
    return f"+{digits[:3]}***{digits[-2:]}"


def _collector_out(state: CollectorState | None) -> CollectorStatusOut:
    if state is None:
        return CollectorStatusOut()
    heartbeat = state.last_heartbeat_at
    stale = False
    if state.status == "running" and heartbeat is not None:
        stale = (utcnow() - heartbeat).total_seconds() > 90
    return CollectorStatusOut(
        status=state.status,
        instance_id=state.instance_id,
        worker_mode=state.worker_mode,
        telegram_username=state.telegram_username,
        telegram_phone_masked=state.telegram_phone_masked,
        started_at=state.started_at,
        last_heartbeat_at=state.last_heartbeat_at,
        last_message_at=state.last_message_at,
        last_import_at=state.last_import_at,
        last_error_at=state.last_error_at,
        last_error=state.last_error,
        messages_processed=state.messages_processed,
        jobs_found=state.jobs_found,
        messages_today=state.messages_today if state.today_date == utcnow().date().isoformat() else 0,
        active_sources=state.active_sources,
        queue_size=state.queue_size,
        stop_requested_at=state.stop_requested_at,
        flood_wait_until=state.flood_wait_until,
        auth_state=state.auth_state,
        last_reconnect_at=state.last_reconnect_at,
        is_stale=stale,
    )


async def _redis_ok() -> str:
    settings = get_settings()
    if not settings.redis_enabled:
        return "disabled"
    try:
        import redis.asyncio as aioredis

        client = aioredis.from_url(settings.redis_url, socket_timeout=2, socket_connect_timeout=2)
        try:
            await client.ping()
        finally:
            await client.aclose()
        return "ok"
    except Exception:
        return "unavailable"


async def _queue_status() -> QueueStatusOut:
    settings = get_settings()
    if not settings.redis_enabled:
        return QueueStatusOut(enabled=False, size=None)
    try:
        import redis.asyncio as aioredis

        client = aioredis.from_url(settings.redis_url, socket_timeout=2, socket_connect_timeout=2)
        try:
            size = await client.zcard(settings.redis_queue_name)
        finally:
            await client.aclose()
        return QueueStatusOut(enabled=True, size=int(size))
    except Exception:
        return QueueStatusOut(enabled=True, size=None)


def _backend_status(redis_state: str) -> BackendStatusOut:
    settings = get_settings()
    return BackendStatusOut(
        status="ok",
        version=__version__,
        database="sqlite" if settings.is_sqlite else "postgresql",
        redis=redis_state,
    )


@router.get("/health", response_model=HealthOut, tags=["system"])
async def health(session: AsyncSession = Depends(get_session)) -> HealthOut:
    from sqlalchemy import text

    try:
        await session.execute(text("SELECT 1"))
        db_state = "ok"
    except Exception:
        db_state = "unavailable"
    redis_state = await _redis_ok()
    return HealthOut(
        status="ok" if db_state == "ok" else "degraded",
        version=__version__,
        database=db_state,
        redis=redis_state,
    )


@router.get("/parser/status", response_model=ParserStatusOut, tags=["parser"])
async def parser_status(
    user=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> ParserStatusOut:
    state = await ensure_collector_state(session)
    await session.commit()
    active_sources = (
        await session.execute(
            select(func.count(Source.id)).where(
                Source.user_id == user.id, Source.deleted_at.is_(None), Source.status == "active"
            )
        )
    ).scalar_one()
    state.active_sources = int(active_sources)
    errors = (
        await session.execute(
            select(ParserLog)
            .where(ParserLog.level.in_(["error", "warning"]))
            .order_by(desc(ParserLog.created_at), desc(ParserLog.id))
            .limit(10)
        )
    ).scalars().all()
    redis_state = await _redis_ok()
    queue = await _queue_status()
    queue.pending, queue.failed, queue.lag_seconds = await queue_stats(session, user.id)
    state.queue_size = queue.pending
    settings = get_settings()
    hints: list[str] = []
    if state.auth_state != "authorized":
        hints.append("Подключите Telegram-аккаунт в разделе «Настройки», чтобы Collector начал собирать сообщения.")
    elif state.status in ("stopped", "error") and not settings.redis_enabled and not settings.collector_enabled:
        hints.append(f"Запустите Collector локально: {LOCAL_COLLECTOR_COMMAND}")
    if state.status == "auth_required":
        hints.append("Требуется повторная авторизация Telegram.")
    return ParserStatusOut(
        collector=_collector_out(state),
        queue=queue,
        backend=_backend_status(redis_state),
        last_import_at=state.last_import_at,
        errors_recent=[ParserLogOut.model_validate(row) for row in errors],
        hints=hints,
    )


@router.post("/parser/retry", tags=["parser"])
async def parser_retry(
    user=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict[str, int]:
    return {"retried": await requeue_failed(session, user.id)}


@router.post("/parser/start", response_model=ParserActionOut, tags=["parser"])
async def parser_start(
    user=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> ParserActionOut:
    state = await ensure_collector_state(session)
    if state.status == "running" and state.last_heartbeat_at is not None:
        fresh = (utcnow() - state.last_heartbeat_at).total_seconds() <= 90
        if fresh:
            return ParserActionOut(status="running", message="Collector уже запущен", enqueued=False)
    credential = (
        await session.execute(select(TelegramCredential).where(TelegramCredential.id == 1))
    ).scalar_one_or_none()
    if credential is None or not credential.is_authorized:
        raise HTTPException(
            status_code=409,
            detail="Telegram-аккаунт не авторизован. Подключите его в разделе «Настройки».",
        )
    state.status = "starting"
    state.stop_requested_at = None
    state.last_error = None
    await session.commit()
    enqueued = await runtime.enqueue_job("run_collector")
    if enqueued:
        return ParserActionOut(status="starting", message="Задача запуска Collector поставлена в очередь", enqueued=True)
    if get_settings().collector_enabled and not get_settings().redis_enabled:
        return ParserActionOut(status="starting", message="Запускаем сбор вакансий", enqueued=False)
    await runtime.publish_event("collector.status", {"status": "starting"})
    return ParserActionOut(
        status="starting",
        message="Collector ожидает запуска (Redis-очередь не настроена)",
        enqueued=False,
        command=LOCAL_COLLECTOR_COMMAND,
    )


@router.post("/parser/stop", response_model=ParserActionOut, tags=["parser"])
async def parser_stop(
    user=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> ParserActionOut:
    state = await ensure_collector_state(session)
    if state.status == "stopped":
        state.stop_requested_at = utcnow()
        await session.commit()
    if state.status in ("stopped", "stopping"):
        return ParserActionOut(status=state.status, message="Collector уже остановлен или останавливается")
    state.stop_requested_at = utcnow()
    state.status = "stopping"
    await session.commit()
    await runtime.publish_event("collector.status", {"status": "stopping"})
    return ParserActionOut(status="stopping", message="Запрошена корректная остановка Collector")


@router.get("/parser/logs", response_model=list[ParserLogOut], tags=["parser"])
async def parser_logs(
    user=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
    limit: int = Query(50, ge=1, le=500),
    level: str | None = Query(None, max_length=16),
    component: str | None = Query(None, max_length=40),
) -> list[ParserLogOut]:
    statement = select(ParserLog).order_by(desc(ParserLog.created_at), desc(ParserLog.id)).limit(limit)
    if level:
        statement = statement.where(ParserLog.level == level.strip().lower())
    if component:
        statement = statement.where(ParserLog.component == component.strip().lower())
    rows = (await session.execute(statement)).scalars().all()
    return [ParserLogOut.model_validate(row) for row in rows]


async def _auth_status_payload(session: AsyncSession) -> dict[str, Any]:
    service = runtime.get_auth_service()
    raw = await service.status(session)
    if hasattr(raw, "model_dump"):
        raw = raw.model_dump()
    return dict(raw or {})


@router.get("/telegram/auth/status", response_model=TelegramAuthStatusOut, tags=["telegram"])
async def telegram_auth_status(
    user=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> TelegramAuthStatusOut:
    raw = await _auth_status_payload(session)
    allowed = set(TelegramAuthStatusOut.model_fields)
    known = {key: value for key, value in raw.items() if key in allowed}
    masked = known.get("phone_masked")
    if masked:
        known["phone_masked"] = _mask_phone(masked) if "*" not in str(masked) else masked
    return TelegramAuthStatusOut(**known)


@router.post("/telegram/qr", response_model=TelegramQRStartOut, tags=["telegram"])
async def telegram_qr(request: Request, response: Response, _: None = Depends(auth_rate_limit),
                      user=Depends(require_admin), session: AsyncSession = Depends(get_session)):
    from app.engines.contracts import TelegramAuthError

    response.headers["Cache-Control"] = "no-store"
    try:
        return await runtime.get_auth_service().start_qr(
            session, user, get_session_factory(), request.app.state.qr_tasks
        )
    except TelegramAuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/telegram/qr/status", response_model=TelegramAuthStepOut, tags=["telegram"])
async def telegram_qr_status(payload: TelegramQRCheckIn, user=Depends(require_admin),
                             session: AsyncSession = Depends(get_session)):
    flow = await session.scalar(select(TelegramAuthFlow).where(
        TelegramAuthFlow.flow_id == payload.flow_id, TelegramAuthFlow.user_id == user.id
    ))
    if flow is None:
        raise HTTPException(status_code=404, detail="Запрос входа не найден.")
    stage = flow.stage
    if stage == "qr_requested" and flow.expires_at <= utcnow():
        stage = "expired"
    return TelegramAuthStepOut(flow_id=flow.flow_id, stage=stage)


@router.post("/telegram/credentials", response_model=TelegramAuthStepOut, tags=["telegram"])
async def telegram_send_code(
    payload: TelegramCredentialsIn,
    _: None = Depends(auth_rate_limit),
    user=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> TelegramAuthStepOut:
    service = runtime.get_auth_service()
    from app.engines.contracts import TelegramAuthError

    try:
        step = await service.send_code(session, user, payload.api_id, payload.api_hash, payload.phone.strip())
    except TelegramAuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    logger.info("Telegram login code requested for user %s", user.id)
    return TelegramAuthStepOut(
        flow_id=step.flow_id,
        stage=step.stage,
        phone_masked=step.phone_masked or _mask_phone(payload.phone),
        message=step.message,
    )


@router.post("/telegram/credentials/verify-code", response_model=TelegramAuthStepOut, tags=["telegram"])
async def telegram_verify_code(
    payload: TelegramCodeIn,
    _: None = Depends(auth_rate_limit),
    user=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> TelegramAuthStepOut:
    service = runtime.get_auth_service()
    from app.engines.contracts import TelegramAuthError

    try:
        step = await service.submit_code(session, payload.flow_id, payload.code.strip())
    except TelegramAuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if step.stage == "completed":
        await session.commit()
        await runtime.publish_event("collector.status", {"auth_state": "authorized"})
    return TelegramAuthStepOut(
        flow_id=step.flow_id,
        stage=step.stage,
        phone_masked=step.phone_masked,
        message=step.message,
    )


@router.post("/telegram/credentials/password", response_model=TelegramAuthStepOut, tags=["telegram"])
async def telegram_submit_password(
    payload: TelegramPasswordIn,
    _: None = Depends(auth_rate_limit),
    user=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> TelegramAuthStepOut:
    service = runtime.get_auth_service()
    from app.engines.contracts import TelegramAuthError

    try:
        step = await service.submit_password(session, payload.flow_id, payload.password)
    except TelegramAuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if step.stage == "completed":
        await session.commit()
        await runtime.publish_event("collector.status", {"auth_state": "authorized"})
    return TelegramAuthStepOut(
        flow_id=step.flow_id,
        stage=step.stage,
        phone_masked=step.phone_masked,
        message=step.message,
    )


@router.post("/telegram/logout", response_model=MessageOut, tags=["telegram"])
async def telegram_logout(
    user=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> MessageOut:
    service = runtime.get_auth_service()
    from app.engines.contracts import TelegramAuthError

    try:
        await service.logout(session)
    except TelegramAuthError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await session.commit()
    await runtime.publish_event("collector.status", {"auth_state": "unauthorized"})
    return MessageOut(detail="Telegram-аккаунт отключён, session-файл удалён")

