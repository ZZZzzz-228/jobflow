"""Safe helpers for loading Telegram credentials and naming session files."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import get_logger
from app.core.security import decrypt_secret
from app.db.models import TelegramCredential

logger = get_logger(__name__)


def sanitize_session_name(name: str | None) -> str:
    """Return a filesystem-safe session name without path traversal."""
    candidate = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(name or "").strip()).strip("._")
    return candidate or "jobagg"


@dataclass(frozen=True)
class AuthorizedCredential:
    """In-memory credentials needed to open the collector gateway."""

    api_id: int
    api_hash: str = field(repr=False)
    session_name: str
    user_id: int | None = None
    phone: str | None = None


def session_file_for(session_name: str, settings: Settings) -> Path:
    """Build the final session path inside the configured session directory."""
    return Path(settings.telegram_session_dir) / f"{sanitize_session_name(session_name)}.session"


async def load_authorized_credential(
    session: AsyncSession,
    settings: Settings,
    *,
    require_session_file: bool = True,
) -> AuthorizedCredential | None:
    """Load the single credential row if it is authorized and usable."""
    credential = (
        await session.execute(select(TelegramCredential).where(TelegramCredential.id == 1))
    ).scalar_one_or_none()
    if credential is None or not credential.is_authorized:
        return None
    if not credential.api_id or credential.api_id <= 0 or not credential.api_hash_encrypted:
        return None
    session_name = sanitize_session_name(credential.session_name)
    if require_session_file:
        session_path = Path(settings.telegram_session_dir) / f"{session_name}.session"
        if not session_path.exists():
            return None
    try:
        api_hash = decrypt_secret(credential.api_hash_encrypted)
    except ValueError:
        logger.warning("Stored Telegram api_hash cannot be decrypted")
        return None
    return AuthorizedCredential(
        api_id=int(credential.api_id),
        api_hash=api_hash,
        session_name=session_name,
        user_id=credential.user_id,
        phone=credential.phone,
    )
