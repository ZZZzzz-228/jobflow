"""FastAPI application factory and process entry point."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.api.deps import api_limiter, auth_limiter, discovery_limiter
from app.api.router import api_router
from app.api.websocket import ws_router
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.core.security import hash_password
from app.db.models import User, UserSettings
from app.db.session import get_session_factory
from app.services.autocollect import supervise_collector
from app.services.ws_manager import redis_event_listener

logger = get_logger(__name__)


async def ensure_admin_user() -> None:
    """Create the initial administrator from environment variables when configured."""
    settings = get_settings()
    if not settings.admin_password:
        return
    if len(settings.admin_password) < 8:
        logger.warning("ADMIN_PASSWORD is shorter than 8 characters; admin user was not created")
        return
    email = settings.admin_email.strip().lower()
    async with get_session_factory()() as session:
        existing = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if existing is not None:
            return
        total_users = (await session.execute(select(func.count(User.id)))).scalar_one()
        role = "admin" if total_users == 0 else "user"
        admin = User(
            email=email,
            username=settings.admin_username or "admin",
            password_hash=hash_password(settings.admin_password),
            role=role,
            is_active=True,
        )
        admin.settings = UserSettings()
        session.add(admin)
        await session.commit()
        logger.info("Initial user %s created with role %s", email, role)


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        stop_event = asyncio.Event()
        listener_task: asyncio.Task[None] | None = None
        try:
            await ensure_admin_user()
        except Exception as exc:
            logger.error("Could not ensure admin user: %s", exc)
        if settings.redis_enabled:
            listener_task = asyncio.create_task(redis_event_listener(stop_event), name="redis-event-listener")
        collector_task = None
        if settings.collector_enabled and not settings.is_test:
            collector_task = asyncio.create_task(supervise_collector(), name="auto-collector")
        app.state.listener_stop = stop_event
        app.state.listener_task = listener_task
        logger.info("%s %s started (env=%s)", settings.app_name, __version__, settings.app_env)
        try:
            yield
        finally:
            stop_event.set()
            tasks = list(app.state.qr_tasks)
            if collector_task:
                tasks.append(collector_task)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if listener_task is not None:
                listener_task.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await listener_task

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description="API агрегатора вакансий из Telegram: источники, ключевые слова, Discovery, аналитика и мониторинг.",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
    )
    app.state.qr_tasks = set()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Accept"],
    )

    @app.middleware("http")
    async def rate_limit_middleware(request: Request, call_next):
        path = request.url.path
        if request.method != "OPTIONS" and path.startswith("/api") and path not in {"/api/health", "/api/auth/providers"}:
            limiter = auth_limiter if path.startswith("/api/auth") or path.startswith("/api/telegram") else api_limiter
            key = request.client.host if request.client else "unknown"
            forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
            if forwarded:
                key = forwarded
            allowed, retry_after = limiter.check(key)
            if not allowed:
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={"detail": "Слишком много запросов. Повторите позже."},
                    headers={"Retry-After": str(retry_after)},
                )
        return await call_next(request)

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else "Ошибка запроса"
        headers = getattr(exc, "headers", None) or {}
        return JSONResponse(status_code=exc.status_code, content={"detail": detail}, headers=headers)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = []
        for item in exc.errors()[:10]:
            loc = ".".join(str(part) for part in item.get("loc", []) if part != "body")
            errors.append({"field": loc, "message": item.get("msg", "Некорректное значение")})
        first = errors[0]["message"] if errors else "Некорректные данные запроса"
        field = errors[0]["field"] if errors and errors[0]["field"] else None
        detail = f"{field}: {first}" if field else first
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"detail": detail, "errors": errors},
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled API error: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content={"detail": "Внутренняя ошибка сервера"})

    app.include_router(api_router)
    app.include_router(ws_router)

    @app.get("/api", include_in_schema=False)
    async def api_root() -> dict[str, str]:
        return {"name": settings.app_name, "version": __version__, "docs": "/api/docs"}

    return app


app = create_app()


__all__ = ["app", "create_app", "discovery_limiter"]

