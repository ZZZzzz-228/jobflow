"""Import all ORM models so metadata and Alembic autogenerate see them."""

from app.db.base import Base
from app.db.models.account import TelegramAuthFlow, TelegramCredential
from app.db.models.job import Favorite, HiddenJob, Job, JobActivity, JobSource
from app.db.models.keyword import Keyword, KeywordGroup
from app.db.models.message import CollectorState, ParserLog, TelegramMessage
from app.db.models.source import SearchQuery, Source, SourceCandidate
from app.db.models.user import User, UserSettings

__all__ = [
    "Base",
    "CollectorState",
    "Favorite",
    "HiddenJob",
    "Job",
    "JobActivity",
    "JobSource",
    "Keyword",
    "KeywordGroup",
    "ParserLog",
    "SearchQuery",
    "Source",
    "SourceCandidate",
    "TelegramAuthFlow",
    "TelegramCredential",
    "TelegramMessage",
    "User",
    "UserSettings",
]

