"""Username, community type, topic and participant heuristics for discovery."""

from __future__ import annotations

import base64
import binascii
import html
import re
from urllib.parse import parse_qs, unquote, urlsplit

USERNAME_RE = re.compile(r"^[a-z0-9_]{5,32}$")
_TME_HOSTS = frozenset(
    {
        "t.me",
        "www.t.me",
        "telegram.me",
        "www.telegram.me",
        "telegram.dog",
        "www.telegram.dog",
    }
)

# Telegram routes that can never be a community username.
SERVICE_PATHS = frozenset(
    {
        "joinchat",
        "share",
        "c",
        "s",
        "addstickers",
        "addemoji",
        "addtheme",
        "addlist",
        "proxy",
        "socks",
        "boost",
        "invite",
        "favicon",
        "iv",
        "contact",
        "confirmphone",
        "login",
        "logout",
        "setlanguage",
    }
)

# Names that match the username format but are navigation words, generic labels
# or Telegram service accounts rather than discoverable communities.
GENERIC_USERNAMES = frozenset(
    {
        "channel",
        "channels",
        "catalog",
        "catalogs",
        "search",
        "results",
        "result",
        "index",
        "home",
        "about",
        "contact",
        "contacts",
        "support",
        "help",
        "faq",
        "login",
        "logout",
        "signup",
        "register",
        "profile",
        "settings",
        "account",
        "accounts",
        "user",
        "users",
        "admin",
        "administrator",
        "moderator",
        "test",
        "testing",
        "demo",
        "example",
        "sample",
        "temp",
        "undefined",
        "null",
        "none",
        "page",
        "pages",
        "list",
        "lists",
        "item",
        "items",
        "more",
        "next",
        "prev",
        "previous",
        "back",
        "public",
        "private",
        "official",
        "telegram",
        "tme",
        "bot",
        "bots",
        "app",
        "apps",
        "web",
        "site",
        "website",
        "link",
        "links",
        "url",
        "urls",
        "info",
        "news",
        "username",
        "group",
        "groups",
        "chat",
        "chats",
        "supergroup",
        "community",
        "communities",
        "channel_link",
        "participants",
        "subscribers",
        "members",
        "online",
        "followers",
        "description",
        "title",
        "preview",
        "view",
        "join",
        "catalog_tgstat",
        "catalog_telemetr",
        "catalog_tlgrm",
        "search_duckduckgo",
        "search_bing",
        "search_yandex",
        "configured_url",
    }
)

_TME_TOKEN_RE = re.compile(
    r"(?<![\w.-])(?:https?://)?(?:www\.)?(?:t\.me|telegram\.me|telegram\.dog)/[^\s<>\"')\]]+",
    re.IGNORECASE,
)
_CATALOG_HANDLE_RE = re.compile(r"/@([A-Za-z0-9_]{5,32})(?:/|$)")
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_WORD_RE = re.compile(r"[a-zа-яё0-9+#]+")

_MAX_PARTICIPANTS = 2_000_000_000
_NUMBER_RE = r"(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
_SUFFIX_RE = r"(?:million|thousand|billion|млрд[а-яё.]*|млн[а-яё.]*|тыс[а-яё.]*|k|m|b)"
_PARTICIPANT_WORDS = (
    r"(?:subscribers?|members?|participants?|followers?|"
    r"подписчик[а-яё]*|участник[а-яё]*|участниц[а-яё]*|читател[а-яё]*)"
)
_PARTICIPANTS_TEXT_RE = re.compile(
    rf"(?P<num1>{_NUMBER_RE})\s*(?P<suffix1>{_SUFFIX_RE})?(?![a-zа-яё])\s*{_PARTICIPANT_WORDS}"
    rf"|{_PARTICIPANT_WORDS}\s*[:\-–—]?\s*(?P<num2>{_NUMBER_RE})\s*(?P<suffix2>{_SUFFIX_RE})?(?![a-zа-яё])",
    re.IGNORECASE,
)

_TOPIC_ORDER = ("IT / разработка", "Дизайн", "Маркетинг", "Копирайтинг", "Фриланс")
_TOPIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "IT / разработка": (
        "разраб",
        "программ",
        "программист",
        "айти",
        "python",
        "javascript",
        "js",
        "typescript",
        "java",
        "kotlin",
        "swift",
        "golang",
        "rust",
        "php",
        "ruby",
        "react",
        "django",
        "flask",
        "fastapi",
        "node",
        "flutter",
        "backend",
        "frontend",
        "fullstack",
        "devops",
        "qa",
        "тестировщ",
        "тестирован",
        "верстк",
        "аналитик",
        "data science",
        "machine learning",
        "нейросет",
        "data",
        "ml",
        "ai",
        "docker",
        "kubernetes",
        "linux",
        "сисадмин",
        "sysadmin",
        "администрир",
        "bitrix",
        "битрикс",
        "1с",
        "android",
        "ios",
        "gamedev",
        "геймдев",
        "developer",
        "software",
        "coding",
        "programming",
        "алгоритм",
        "база данных",
        "базы данных",
        "sql",
        "api",
        "c++",
        "c#",
    ),
    "Дизайн": (
        "дизайн",
        "design",
        "ui",
        "ux",
        "figma",
        "photoshop",
        "illustrator",
        "графическ",
        "motion",
        "анимац",
        "3d",
        "blender",
        "художник",
        "типограф",
        "шрифт",
        "макет",
    ),
    "Маркетинг": (
        "маркетинг",
        "маркет",
        "marketing",
        "smm",
        "реклам",
        "таргет",
        "seo",
        "продвижен",
        "бренд",
        "трафик",
        "influencer",
        "блогер",
        "advertis",
        "арбитраж",
        "воронк",
        "crm",
        "ecommerce",
        "e-commerce",
        "pr",
        "пиар",
    ),
    "Копирайтинг": (
        "копирайт",
        "copywrit",
        "копирайтер",
        "текст",
        "контент",
        "редактор",
        "редактур",
        "статья",
        "статьи",
        "перевод",
        "сценарий",
        "writer",
        "writing",
        "content",
        "корректор",
        "журналист",
        "блог",
        "нейминг",
        "сторителл",
    ),
    "Фриланс": (
        "фриланс",
        "freelanc",
        "удаленн",
        "удалённ",
        "удаленк",
        "remote",
        "подработк",
        "заказ",
        "бирж",
        "upwork",
        "kwork",
        "fl.ru",
        "проектная работа",
        "gig",
        "самозанят",
    ),
}


def clean_text(value: object, max_length: int = 600) -> str | None:
    """Unescape, collapse whitespace and trim arbitrary text to ``max_length``."""
    if value is None:
        return None
    text = value if isinstance(value, str) else str(value)
    text = html.unescape(text)
    if "<" in text and ">" in text:
        text = _TAG_RE.sub(" ", text)
    text = _WS_RE.sub(" ", text).strip()
    if not text:
        return None
    if max_length > 0 and len(text) > max_length:
        text = text[:max_length].rstrip()
    return text or None


def is_valid_username(username: str, *, reject_generic: bool = True) -> bool:
    """Return True when ``username`` is a plausible public Telegram username."""
    if not USERNAME_RE.fullmatch(username):
        return False
    if not any(char.isalpha() for char in username):
        return False
    if len(set(username)) <= 1 and len(username) < 10:
        return False
    if username in SERVICE_PATHS:
        return False
    if reject_generic and username in GENERIC_USERNAMES:
        return False
    return True


def _decode_bing_token(token: str) -> str | None:
    payload = token[2:]
    if not payload:
        return None
    padded = payload + "=" * (-len(payload) % 4)
    for decoder in (base64.urlsafe_b64decode, base64.b64decode):
        try:
            decoded = decoder(padded.encode("ascii")).decode("utf-8")
        except (binascii.Error, ValueError, UnicodeDecodeError):
            continue
        if decoded.startswith(("http://", "https://")):
            return decoded
    return None


def unwrap_redirect_url(url: str) -> str:
    """Unwrap DuckDuckGo and Bing HTML-search redirect links when possible."""
    try:
        parsed = urlsplit(url)
    except ValueError:
        return url
    query = parse_qs(parsed.query)
    if "uddg" in query and query["uddg"]:
        return query["uddg"][0]
    if "u" in query and query["u"]:
        value = query["u"][0]
        if value.startswith("a1"):
            decoded = _decode_bing_token(value)
            if decoded:
                return decoded
    return url


def extract_catalog_handle_from_url(
    url: str,
    *,
    page_host: str | None = None,
    reject_generic: bool = True,
) -> str | None:
    """Extract an explicit ``@username`` handle from a catalog page link."""
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if page_host:
        expected = page_host.lower().removeprefix("www.")
        if host and host != expected and not host.endswith("." + expected):
            return None
    match = _CATALOG_HANDLE_RE.search(parsed.path or "")
    if not match:
        return None
    candidate = match.group(1).lower()
    return candidate if is_valid_username(candidate, reject_generic=reject_generic) else None


def extract_username_from_url(
    url: str,
    *,
    allow_catalog_handle: bool = False,
    page_host: str | None = None,
    reject_generic: bool = True,
) -> str | None:
    """Extract a normalized Telegram username from a URL, rejecting service links."""
    if not isinstance(url, str):
        return None
    raw = url.strip()
    if not raw:
        return None
    if raw.startswith("//"):
        raw = "https:" + raw
    elif "://" not in raw and not raw.lower().startswith("tg:"):
        if re.match(r"^(?:www\.)?(?:t\.me|telegram\.me|telegram\.dog)/", raw, re.IGNORECASE):
            raw = "https://" + raw
        elif allow_catalog_handle and raw.startswith("/"):
            return extract_catalog_handle_from_url(raw, page_host=page_host, reject_generic=reject_generic)
        else:
            return None
    raw = unwrap_redirect_url(raw)
    try:
        parsed = urlsplit(raw)
    except ValueError:
        return None
    scheme = parsed.scheme.lower()
    if scheme == "tg":
        if (parsed.hostname or parsed.netloc or "").lower() != "resolve":
            return None
        domain = (parse_qs(parsed.query).get("domain") or [""])[0].strip().lstrip("@").lower()
        return domain if is_valid_username(domain, reject_generic=reject_generic) else None
    host = (parsed.hostname or "").lower()
    if host not in _TME_HOSTS:
        if allow_catalog_handle:
            return extract_catalog_handle_from_url(raw, page_host=page_host, reject_generic=reject_generic)
        return None
    segments = [unquote(segment) for segment in (parsed.path or "").split("/") if segment]
    if not segments:
        return None
    if segments[0].lower() == "s":
        if len(segments) < 2:
            return None
        candidate = segments[1]
    else:
        candidate = segments[0]
    if candidate.startswith("+"):
        return None
    candidate = candidate.lower()
    return candidate if is_valid_username(candidate, reject_generic=reject_generic) else None


def normalize_username(value: object, *, reject_generic: bool = True) -> str | None:
    """Normalize a username or t.me link to lowercase, or return None if invalid."""
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    if "://" in raw or raw.startswith("//") or "/" in raw:
        return extract_username_from_url(raw, reject_generic=reject_generic)
    username = raw.lstrip("@").strip().lower()
    return username if is_valid_username(username, reject_generic=reject_generic) else None


def extract_usernames_from_text(text: str, *, reject_generic: bool = True) -> list[str]:
    """Find t.me usernames mentioned inside free-form text, in appearance order."""
    if not isinstance(text, str) or not text:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for match in _TME_TOKEN_RE.finditer(text):
        token = match.group(0).rstrip(".,;:!?)]}>\"'")
        username = normalize_username(token, reject_generic=reject_generic)
        if username and username not in seen:
            seen.add(username)
            found.append(username)
    return found


def normalize_community_type(value: object) -> str:
    """Map type labels or descriptive text to channel|group|supergroup|unknown."""
    if value is None:
        return "unknown"
    text = str(value).strip().lower().replace("ё", "е")
    if not text:
        return "unknown"
    if "supergroup" in text or "супергрупп" in text:
        return "supergroup"
    if (
        re.search(r"\b(?:groups?|chats?|members?|participants?)\b", text)
        or "групп" in text
        or "чат" in text
        or "участник" in text
        or "участниц" in text
    ):
        return "group"
    if (
        re.search(r"\b(?:channels?|subscribers?|followers?)\b", text)
        or "канал" in text
        or "подписчик" in text
    ):
        return "channel"
    return "unknown"


def community_type_from_url(url: str | None) -> str:
    """Use URL structure hints (t.me/s/<name> is a public channel preview)."""
    if not url:
        return "unknown"
    try:
        parsed = urlsplit(url)
    except ValueError:
        return "unknown"
    segments = [segment for segment in (parsed.path or "").split("/") if segment]
    if segments and segments[0].lower() == "s" and len(segments) >= 2:
        return "channel"
    return "unknown"


def _keyword_hits(text: str, keywords: tuple[str, ...]) -> int:
    lowered = text.lower().replace("ё", "е")
    tokens = _WORD_RE.findall(lowered)
    if not tokens:
        return 0
    token_set = set(tokens)
    hits = 0
    for keyword in keywords:
        normalized_keyword = keyword.lower().replace("ё", "е")
        if any(separator in normalized_keyword for separator in (" ", "-", ".")):
            if normalized_keyword in lowered:
                hits += 1
            continue
        if normalized_keyword in token_set:
            hits += 1
            continue
        if len(normalized_keyword) >= 4 and any(
            token.startswith(normalized_keyword) for token in token_set
        ):
            hits += 1
    return hits


def infer_topic(query: str | None = "", title: str | None = None, description: str | None = None) -> str | None:
    """Infer a broad community topic from the search query, title and description."""
    query_text = query or ""
    title_text = title or ""
    description_text = description or ""
    scores: dict[str, int] = {}
    for topic in _TOPIC_ORDER:
        keywords = _TOPIC_KEYWORDS[topic]
        score = (
            3 * _keyword_hits(query_text, keywords)
            + 2 * _keyword_hits(title_text, keywords)
            + _keyword_hits(description_text, keywords)
        )
        if score > 0:
            scores[topic] = score
    if not scores:
        return None
    return max(scores, key=lambda topic: scores[topic])


def _number_with_multiplier(raw_number: str, suffix: str | None) -> float | None:
    raw = raw_number.replace(" ", "").replace("\u00a0", "").replace("\u202f", "")
    suffix = (suffix or "").lower().rstrip(".")
    if suffix.startswith("тыс") or suffix in {"k", "thousand"} or suffix.startswith("thousand"):
        multiplier = 1_000.0
    elif suffix.startswith(("млн", "million")) or suffix == "m":
        multiplier = 1_000_000.0
    elif suffix.startswith(("млрд", "billion")) or suffix == "b":
        multiplier = 1_000_000_000.0
    else:
        multiplier = 1.0
    if "," in raw and "." in raw:
        decimal_sep = "," if raw.rfind(",") > raw.rfind(".") else "."
        thousands_sep = "." if decimal_sep == "," else ","
        raw = raw.replace(thousands_sep, "").replace(decimal_sep, ".")
    elif "," in raw:
        parts = raw.split(",")
        if len(parts) == 2 and (multiplier != 1.0 or len(parts[1]) != 3):
            raw = parts[0] + "." + parts[1]
        else:
            raw = raw.replace(",", "")
    elif "." in raw:
        parts = raw.split(".")
        if len(parts) > 2 or (multiplier == 1.0 and len(parts[-1]) == 3):
            raw = raw.replace(".", "")
    try:
        value = float(raw) * multiplier
    except ValueError:
        return None
    if not (0 < value <= _MAX_PARTICIPANTS + 0.5):
        return None
    return value


def parse_participants(value: object) -> int | None:
    """Parse a participant/subscriber count (int, float or human-readable string)."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if 0 < value <= _MAX_PARTICIPANTS else None
    if isinstance(value, float):
        if not (value > 0) or value != value:
            return None
        rounded = int(round(value))
        return rounded if 0 < rounded <= _MAX_PARTICIPANTS else None
    if not isinstance(value, str):
        return None
    text = value.strip().lower().replace("\u00a0", " ").replace("\u202f", " ")
    if not text:
        return None
    match = re.search(
        rf"(?P<num>{_NUMBER_RE})\s*(?P<suffix>{_SUFFIX_RE})?(?![a-zа-яё])",
        text,
        re.IGNORECASE,
    )
    if not match:
        return None
    parsed = _number_with_multiplier(match.group("num"), match.group("suffix"))
    if parsed is None:
        return None
    result = int(round(parsed))
    return result if 0 < result <= _MAX_PARTICIPANTS else None


def extract_participants_from_text(text: str | None) -> int | None:
    """Find the first 'N subscribers/members/участников' phrase and parse the count."""
    if not isinstance(text, str) or not text.strip():
        return None
    normalized = text.replace("\u00a0", " ").replace("\u202f", " ").replace("ё", "е")
    for match in _PARTICIPANTS_TEXT_RE.finditer(normalized):
        number = match.group("num1") or match.group("num2")
        suffix = match.group("suffix1") or match.group("suffix2")
        if not number:
            continue
        parsed = _number_with_multiplier(number, suffix)
        if parsed is None:
            continue
        result = int(round(parsed))
        if 0 < result <= _MAX_PARTICIPANTS:
            return result
    return None
