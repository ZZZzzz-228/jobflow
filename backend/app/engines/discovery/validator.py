"""Community availability validation via a public t.me page or an injected checker."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

import httpx
from bs4 import BeautifulSoup

from app.core.config import get_settings
from app.core.logging import get_logger
from app.engines.discovery.base import DEFAULT_HEADERS
from app.engines.discovery.normalization import (
    clean_text,
    extract_participants_from_text,
    normalize_community_type,
    normalize_username,
    parse_participants,
)

logger = get_logger(__name__)

Checker = Callable[[str], Awaitable[Mapping[str, Any] | None]]


@runtime_checkable
class CommunityChecker(Protocol):
    """Callable that checks a Telegram username and returns raw availability data."""

    async def __call__(self, username: str, /) -> Mapping[str, Any] | None: ...


@dataclass(frozen=True)
class ValidationResult:
    """Result of validating a discovered community."""

    valid: bool = False
    title: str | None = None
    chat_id: int | None = None
    community_type: str = "unknown"
    participants_count: int | None = None
    description: str | None = None
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        """Serialize the result for API responses."""
        return {
            "valid": self.valid,
            "title": self.title,
            "chat_id": self.chat_id,
            "community_type": self.community_type,
            "participants_count": self.participants_count,
            "description": self.description,
            "error": self.error,
        }


_GENERIC_TITLE_PREFIXES = (
    "telegram: contact @",
    "telegram: view @",
    "telegram: join group chat",
)
_GENERIC_DESCRIPTIONS = {
    "view in telegram",
    "open in telegram",
    "telegram: contact",
    "telegram: view",
}
_NOT_FOUND_MARKERS = (
    "if you have telegram, you can contact @",
    "if you have telegram, you can view and join @",
)
_CHAT_ID_PATTERNS = (
    re.compile(r'"channel_id"\s*:\s*(-?\d+)'),
    re.compile(r'"chat_id"\s*:\s*(-?\d+)'),
    re.compile(r'data-channel-id=["\'](-?\d+)["\']'),
    re.compile(r'data-chat-id=["\'](-?\d+)["\']'),
)


def _is_generic_tg_title(title: str) -> bool:
    lowered = title.strip().lower()
    if lowered in {"telegram", "telegram messenger"}:
        return True
    return lowered.startswith(_GENERIC_TITLE_PREFIXES)


def _is_generic_tg_description(description: str) -> bool:
    lowered = description.strip().lower()
    if lowered in _GENERIC_DESCRIPTIONS:
        return True
    return lowered.startswith(("if you have telegram", "you can contact @", "you can view and join @"))


def _meta_content(soup: BeautifulSoup, property_name: str) -> str | None:
    for attribute in ("property", "name"):
        tag = soup.find("meta", attrs={attribute: property_name})
        if tag is not None:
            content = tag.get("content")
            if content:
                return str(content)
    return None


def _extract_chat_id(html_text: str) -> int | None:
    for pattern in _CHAT_ID_PATTERNS:
        match = pattern.search(html_text)
        if not match:
            continue
        try:
            value = int(match.group(1))
        except ValueError:
            continue
        if value != 0:
            return value
    return None


def parse_telegram_page_html(html_text: str, username: str = "") -> dict[str, Any] | None:
    """Parse public ``https://t.me/<username>`` HTML into raw validation data.

    Returns None when the page looks like a missing or non-public username.
    """
    if not isinstance(html_text, str) or not html_text.strip():
        return None
    try:
        soup = BeautifulSoup(html_text, "html.parser")
    except Exception:
        return None
    og_title = clean_text(_meta_content(soup, "og:title"), 255)
    og_description = clean_text(_meta_content(soup, "og:description"), 700)
    title_node = soup.select_one(".tgme_page_title")
    extra_node = soup.select_one(".tgme_page_extra")
    description_node = soup.select_one(".tgme_page_description")
    page_title = clean_text(title_node.get_text(" ", strip=True), 255) if title_node is not None else None
    page_extra = clean_text(extra_node.get_text(" ", strip=True), 300) if extra_node is not None else None
    page_description = (
        clean_text(description_node.get_text(" ", strip=True), 700)
        if description_node is not None
        else None
    )
    title = page_title or (og_title if og_title and not _is_generic_tg_title(og_title) else None)
    description = page_description or (
        og_description if og_description and not _is_generic_tg_description(og_description) else None
    )
    if title and description and title.lower() == description.lower():
        description = None
    preview_node = soup.select_one(".tgme_page")
    page_text = clean_text((preview_node or soup).get_text(" ", strip=True), 2500) or ""
    lowered_page = page_text.lower()
    if any(marker in lowered_page for marker in _NOT_FOUND_MARKERS) and not page_title:
        return None
    if not title and not page_extra:
        return None
    if title and _is_generic_tg_title(title) and not page_extra:
        return None
    extra_text = page_extra or ""
    community_type = normalize_community_type(extra_text)
    if community_type == "unknown":
        community_type = normalize_community_type(lowered_page)
    participants = extract_participants_from_text(extra_text) if extra_text else None
    if participants is None and not extra_text:
        participants = extract_participants_from_text(page_text)
    return {
        "valid": True,
        "title": title,
        "chat_id": _extract_chat_id(html_text),
        "community_type": community_type,
        "participants_count": participants,
        "description": description,
    }


async def check_telegram_page(
    username: str,
    *,
    client: httpx.AsyncClient | None = None,
    timeout: float | None = None,
) -> dict[str, Any] | None:
    """Fetch the public ``https://t.me/<username>`` page and parse its metadata."""
    normalized = normalize_username(username, reject_generic=False)
    if normalized is None:
        return None
    url = f"https://t.me/{normalized}"
    own_client = client is None
    if own_client:
        effective_timeout = (
            timeout if timeout is not None else get_settings().discovery_request_timeout_seconds
        )
        client = httpx.AsyncClient(
            timeout=effective_timeout,
            headers=dict(DEFAULT_HEADERS),
            follow_redirects=True,
        )
    assert client is not None
    request_timeout = None if own_client else timeout
    try:
        if request_timeout is None:
            response = await client.get(url, follow_redirects=True)
        else:
            response = await client.get(url, follow_redirects=True, timeout=request_timeout)
    finally:
        if own_client:
            await client.aclose()
    if response.status_code == 404:
        return None
    if response.status_code >= 400:
        raise RuntimeError(f"HTTP {response.status_code}")
    try:
        html_text = response.text
    except Exception:
        return None
    return parse_telegram_page_html(html_text, normalized)


def _first_present(data: Mapping[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        if key in data and data[key] is not None:
            return data[key]
    return None


def _coerce_chat_id(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value != 0 else None
    if isinstance(value, float):
        return int(value) if value.is_integer() and value != 0 else None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            parsed = int(text)
        except ValueError:
            return None
        return parsed if parsed != 0 else None
    return None


class CommunityValidator:
    """Validate discovery candidates through a public t.me page or injected checker.

    ``checker`` can be supplied to the constructor or per ``check()`` call (the
    per-call value wins). Without a checker the public page
    ``https://t.me/<username>`` is fetched, using the injected ``client`` when
    provided. All checker and network errors are converted into an invalid
    ``ValidationResult`` instead of propagating.
    """

    def __init__(
        self,
        checker: Checker | None = None,
        *,
        client: httpx.AsyncClient | None = None,
        timeout: float | None = None,
    ) -> None:
        if checker is not None and not callable(checker):
            raise TypeError("checker must be callable")
        self._checker = checker
        self._client = client
        self._timeout = timeout

    async def check(self, username: str, *, checker: Checker | None = None) -> ValidationResult:
        """Check whether ``username`` is a reachable public Telegram community."""
        normalized = normalize_username(username, reject_generic=False)
        if normalized is None:
            return ValidationResult(valid=False, error="Некорректный username сообщества")
        active_checker: Checker | None = checker if checker is not None else self._checker
        if active_checker is not None and not callable(active_checker):
            return ValidationResult(valid=False, error="Некорректная проверка доступности")
        try:
            if active_checker is not None:
                raw: Any = await active_checker(normalized)
            else:
                raw = await self._check_public_page(normalized)
        except Exception as exc:
            detail = clean_text(str(exc), 300) or exc.__class__.__name__
            logger.warning("Community validation failed for %s: %s", normalized, exc.__class__.__name__)
            return ValidationResult(valid=False, error=f"Ошибка проверки: {detail}")
        return self._to_result(raw)

    async def _check_public_page(self, username: str) -> Mapping[str, Any] | None:
        if self._client is not None:
            return await check_telegram_page(username, client=self._client, timeout=self._timeout)
        return await check_telegram_page(username, timeout=self._timeout)

    @staticmethod
    def _to_result(raw: Any) -> ValidationResult:
        if raw is None:
            return ValidationResult(valid=False, error="Сообщество не найдено или недоступно")
        if not isinstance(raw, Mapping):
            return ValidationResult(valid=False, error="Некорректный ответ проверки")
        if not raw:
            return ValidationResult(valid=False, error="Сообщество не найдено или недоступно")
        valid_flag = raw.get("valid", raw.get("ok", raw.get("exists", True)))
        valid = bool(valid_flag)
        error_value = raw.get("error") or raw.get("message") or raw.get("reason")
        error = clean_text(str(error_value), 500) if error_value else None
        title = clean_text(_first_present(raw, ("title", "name")), 255)
        if title is None:
            first_name = clean_text(raw.get("first_name"), 120)
            last_name = clean_text(raw.get("last_name"), 120)
            if first_name:
                title = clean_text(f"{first_name} {last_name}" if last_name else first_name, 255)
        description = clean_text(_first_present(raw, ("description", "about", "bio")), 700)
        chat_id = _coerce_chat_id(_first_present(raw, ("chat_id", "channel_id", "id")))
        community_type = normalize_community_type(
            _first_present(raw, ("community_type", "type", "kind"))
        )
        if community_type == "unknown" and raw.get("megagroup"):
            community_type = "supergroup"
        participants = parse_participants(
            _first_present(
                raw,
                (
                    "participants_count",
                    "participants",
                    "members_count",
                    "members",
                    "subscribers",
                    "subscribers_count",
                ),
            )
        )
        if not valid and error is None:
            error = "Сообщество не найдено или недоступно"
        return ValidationResult(
            valid=valid,
            title=title,
            chat_id=chat_id,
            community_type=community_type,
            participants_count=participants,
            description=description,
            error=None if valid else error,
        )
