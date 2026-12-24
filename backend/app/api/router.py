"""Aggregated API router mounted under /api."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.routers import admin, auth, discovery, jobs, keywords, parser, sources, statistics

api_router = APIRouter(prefix="/api")
api_router.include_router(auth.router)
api_router.include_router(auth.settings_router)
api_router.include_router(admin.router)
api_router.include_router(jobs.router)
api_router.include_router(sources.router)
api_router.include_router(keywords.router)
api_router.include_router(keywords.groups_router)
api_router.include_router(discovery.router)
api_router.include_router(statistics.router)
api_router.include_router(parser.router)

