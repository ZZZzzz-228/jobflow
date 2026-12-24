"""Rule-based vacancy extraction from free-form Telegram message text."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any

from app.engines.contracts import KeywordMatchResult, ParsedJob
from app.engines.salary.extractor import extract_salary

_EMOJI_RE = re.compile(
    "["
    "\U0001F000-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0001F1E6-\U0001F1FF"
    "\u2190-\u21FF"
    "\u2B00-\u2BFF"
    "]",
    flags=re.UNICODE,
)
_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_TG_LINK_RE = re.compile(r"(?:https?://)?(?:t\.me|telegram\.me)/([A-Za-z0-9_]{4,32})", re.IGNORECASE)
_TG_AT_RE = re.compile(r"(?<![A-Za-z0-9_.])@([A-Za-z][A-Za-z0-9_]{3,31})")
_TME_RESERVED = {
    "joinchat",
    "share",
    "addstickers",
    "addemoji",
    "addtheme",
    "proxy",
    "socks",
    "c",
    "s",
    "contact",
    "login",
    "confirmphone",
    "setlanguage",
}

_PROFESSION_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("devops", ("devops", "девопс", "kubernetes", "docker", "sre", "инфраструктур", "ci/cd")),
    ("qa", ("qa", "тестировщ", "тестирован", "autotest", "selenium", "playwright")),
    ("designer", ("дизайн", "design", "ui/ux", "figma", "ux", "ui ", "иллюстрат", "верстальщик")),
    ("copywriter", ("копирайт", "copywrit", "редактор", "контент-менеджер", "автор текст")),
    ("marketing", ("маркет", "marketing", "smm", "seo", "таргет", "реклам", "трафик-менеджер")),
    ("analyst", ("аналит", "analyst", "data", "bi ", "аналитик", "дата-сайентист")),
    ("support", ("поддержк", "support", "helpdesk", "оператор", "консультант")),
    ("manager", ("менеджер", "manager", "продакт", "продюсер", "руководител", "директор", "администратор")),
    (
        "developer",
        (
            "разработ",
            "developer",
            "программист",
            "python",
            "java",
            "javascript",
            "typescript",
            "frontend",
            "backend",
            "fullstack",
            "фронтенд",
            "бэкенд",
            "android",
            "ios",
            "php",
            "golang",
            "c#",
            "c++",
            "flutter",
            "react",
            "django",
            "node",
            "верстальщик",
        ),
    ),
)

_WORK_FORMAT: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("hybrid", ("гибрид", "hybrid", "частично удал")),
    ("remote", ("удален", "удалён", "удал", "remote", "дистанцион", "из дома", "home office", "homeoffice")),
    ("office", ("офис", "office", "в офис", "на месте", "onsite", "on-site")),
)

_EMPLOYMENT: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("internship", ("стажиров", "intern", "стажёр", "стажер")),
    ("freelance", ("фриланс", "freelance", "самозанят")),
    ("contract", ("контракт", "contract", "срочн", "гпх")),
    ("part_time", ("part-time", "part time", "parttime", "неполн", "подработ")),
    ("full_time", ("full-time", "full time", "fulltime", "полная занятость", "полный день")),
)

_LOCATION_PATTERNS = (
    re.compile(r"(?im)^\s*(?:локация|город|местоположение|location|city)\s*[:—-]\s*(.+)$"),
    re.compile(r"(?i)\b(?:в\s+городе|город|г\.)\s+([А-ЯЁ][а-яё-]+(?:\s+[А-ЯЁ][а-яё-]+)?)"),
    re.compile(
        r"(?i)\b(moscow|spb|санкт-петербург|москва|казань|новосибирск|екатеринбург|алматы|астана|"
        r"минск|тбилиси|ереван|баку|варшава|берлин|london|new york)\b"
    ),
)

_EXPERIENCE_PATTERNS = (
    re.compile(r"(?i)опыт\s+(?:работы\s+)?(?:от|не менее|более)\s+([^\n,.;]{1,40})"),
    re.compile(r"(?i)(?:experience|опыт\s+работы|опыт)\s*[:—-]\s*([^\n,.;]{1,40})"),
    re.compile(r"(?i)\b(?:junior|middle|senior|lead|intern|стажер|стажёр)\b"),
    re.compile(r"(?i)(?:от\s+)?(\d+\s*(?:[-–]\s*\d+)?\s*(?:год[а-яё]*|лет|years?))"),
)

_TITLE_HINT_RE = re.compile(
    r"(?i)(?:разработ|developer|менеджер|дизайнер|копирайт|маркетолог|аналитик|программист|"
    r"специалист|инженер|администратор|руководител|редактор|тестировщ|верстальщик|smm|seo|devops|qa)"
)

_SKILL_WORDS = (
    "postgresql", "javascript", "typescript", "kubernetes", "terraform", "playwright",
    "selenium", "illustrator", "photoshop", "wordpress", "битрикс", "amocrm", "graphql",
    "docker", "fastapi", "django", "python", "flask", "mysql", "redis", "linux", "angular",
    "flutter", "laravel", "tableau", "figma", "excel", "pytest", "ansible", "azure", "react",
    "vue", "node", "nodejs", "java", "kotlin", "swift", "html", "sass", "rest", "excel",
    "golang", "php", "sql", "git", "aws", "gcp", "seo", "smm", "ui/ux", "c++", "c#", "go",
    "ux", "ui", "1c",
)

_CONTACT_CANDIDATE_RE = re.compile(
    r"(?<![A-Za-z0-9_.])("
    r"https?://t\.me/[A-Za-z0-9_]{4,32}"
    r"|@[A-Za-z][A-Za-z0-9_]{3,31}"
    r"|[\w.+-]+@[\w-]+\.[\w.-]+"
    r"|\+?\d[\d\s().-]{8,}\d"
    r")",
    re.IGNORECASE,
)

_INLINE_LINK_RE = re.compile(
    r"!?\[([^\[\]]*)\]\(\s*(?:https?://|www\.|t\.me/|tg://)[^)\n]*\)?",
    re.IGNORECASE,
)


def _flatten(value: str) -> str:
    """Lowercase text and replace `ё` with `е`."""
    return value.lower().replace("ё", "е")


def normalize_text(text: str | None) -> str:
    """NFKC, lowercase, strip emoji/URLs and collapse whitespace."""
    if not text:
        return ""
    value = unicodedata.normalize("NFKC", str(text))
    value = _EMOJI_RE.sub(" ", value)
    value = _URL_RE.sub(" ", value)
    value = value.replace("\u00a0", " ").replace("\u202f", " ").replace("ё", "е").replace("Ё", "Е")
    value = re.sub(r"\s+", " ", value).strip().lower()
    return value


def text_hash(normalized: str) -> str:
    """SHA-256 hex digest of the normalized text."""
    return hashlib.sha256((normalized or "").encode("utf-8")).hexdigest()


def _infer_profession(text: str) -> str | None:
    lowered = _flatten(text)
    best: tuple[int, str] | None = None
    for profession, keys in _PROFESSION_KEYWORDS:
        hits = 0
        for key in keys:
            if not key:
                continue
            if re.search(rf"(?<![A-Za-z]){re.escape(key)}", lowered):
                hits += 1
        if hits and (best is None or hits > best[0]):
            best = (hits, profession)
    return best[1] if best else None


def clean_inline_text(value: str | None) -> str:
    """Strip Telegram markdown and service characters from a short text line."""
    text = str(value or "")
    for _ in range(4):
        updated = _INLINE_LINK_RE.sub(r"\1", text)
        if updated == text:
            break
        text = updated
    text = re.sub(r"\]\(\s*(?:https?://|www\.|t\.me/)[^)\n]*\)?", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\bhttps?://\S+", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\*\*|__|~~|\x60+", "", text)
    text = re.sub(r"(^|[\s(«\"'—–-])\*(?=\S)([^*\n]+?)\*(?=$|[\s.,;:!?)»\"'])", r"\1\2", text)
    text = re.sub(r"(^|[\s(«\"'—–-])_(?=\S)([^_\n]+?)_(?=$|[\s.,;:!?)»\"'])", r"\1\2", text)
    text = re.sub(r"\*(?=\S)", "", text)
    text = re.sub(r"(^|\s)#(?=[A-Za-zА-Яа-яЁё0-9])", r"\1", text)
    text = re.sub(r"(?<=[A-Za-zА-Яа-яЁё0-9])_+(?=[A-Za-zА-Яа-яЁё0-9])", " ", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s*\\+\s*", " / ", text)
    return text.strip(" -—–•·|:;,.")


def _infer_title(lines: list[str], profession: str | None) -> str | None:
    for line in lines[:12]:
        candidate = clean_inline_text(line.strip(" -—–•·*:|#"))
        if len(candidate) < 3 or len(candidate) > 120:
            continue
        low = _flatten(candidate)
        if low.startswith(("вакансия", "ищем", "нужен", "нужна", "требуется", "внимание", "добавить", "пишите", "связь")):
            parts = re.split(r"[:—–-]", candidate, maxsplit=1)
            candidate = parts[1].strip() if len(parts) > 1 else ""
            if len(candidate) < 3:
                continue
        if _TITLE_HINT_RE.search(candidate):
            return candidate[:255]
    if profession:
        return {
            "developer": "Разработчик",
            "designer": "Дизайнер",
            "copywriter": "Копирайтер",
            "marketing": "Маркетолог",
            "analyst": "Аналитик",
            "devops": "DevOps-инженер",
            "qa": "QA-инженер",
            "manager": "Менеджер",
            "support": "Специалист поддержки",
        }.get(profession)
    first = next((line.strip()[:120] for line in lines if line.strip()), "")
    return first or None


def _extract_contacts(text: str) -> tuple[str | None, str | None]:
    """Return (contact field, telegram_username) found inside the message text only."""
    found: list[str] = []
    username: str | None = None
    for match in _CONTACT_CANDIDATE_RE.finditer(text or ""):
        value = match.group(1).strip(" ,;")
        if not value:
            continue
        if value[0].isdigit() or value.startswith("+"):
            digits = re.sub(r"\D", "", value)
            if not 10 <= len(digits) <= 15 or re.search(r"\d\s+[-–—]\s+\d", value):
                continue
            looks_like_phone = (
                value.startswith("+")
                or "(" in value
                or re.fullmatch(r"[78]\d{10}", value) is not None
                or re.fullmatch(r"[78][\s-]\d{3}[\s-]\d{3}[\s-]\d{2}[\s-]\d{2}", value) is not None
            )
            if not looks_like_phone:
                continue
        if value.startswith("@"):
            handle = value[1:].lower()
            if handle in _TME_RESERVED:
                continue
            username = username or handle
        elif "t.me/" in value.lower():
            link = _TG_LINK_RE.search(value)
            if link is None:
                continue
            handle = link.group(1).lower()
            if handle in _TME_RESERVED:
                continue
            username = username or handle
        if value not in found:
            found.append(value)
    if username is None:
        for match in _TG_AT_RE.finditer(text or ""):
            handle = match.group(1).lower()
            if handle not in _TME_RESERVED:
                username = handle
                break
    contact = ", ".join(found[:6])[:500] if found else None
    return contact, username


def extract_job(
    message: Any,
    source: Any | None,
    *,
    keywords: KeywordMatchResult | None = None,
    extra_contacts: list[str] | None = None,
) -> ParsedJob:
    """Extract structured vacancy fields from a TelegramMessage-compatible object.

    Missing values stay None; the source username is never used as contact data.
    """
    _ = source
    raw_text = str(getattr(message, "text", None) or "")
    if not raw_text.strip():
        normalized = ""
        kw_empty = keywords or KeywordMatchResult(matched=False)
        return ParsedJob(
            normalized_text=normalized,
            text_hash=text_hash(normalized),
            matched_keywords=tuple(kw_empty.matched_terms),
            relevance_score=float(kw_empty.relevance_score),
        )

    normalized = normalize_text(raw_text)
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    profession = _infer_profession(raw_text)
    title = _infer_title(lines, profession)
    salary = extract_salary(raw_text)
    description = raw_text.strip()[:4000]
    lowered = _flatten(raw_text)

    work_format: str | None = None
    for fmt, keys in _WORK_FORMAT:
        if any(key in lowered for key in keys):
            work_format = fmt
            break
    if work_format is None:
        work_format = "unknown"

    employment_type: str | None = None
    for kind, keys in _EMPLOYMENT:
        if any(key in lowered for key in keys):
            employment_type = kind
            break

    location: str | None = None
    for pattern in _LOCATION_PATTERNS:
        match = pattern.search(raw_text)
        if match:
            value = match.group(1 if match.lastindex else 0).strip(" :—-,.")
            if value and len(value) <= 160:
                location = value
                break
    if location is None and work_format == "remote":
        location = "Remote"

    experience: str | None = None
    for pattern in _EXPERIENCE_PATTERNS:
        match = pattern.search(raw_text)
        if match:
            value = match.group(1 if match.lastindex else 0).strip(" :-—,.")
            if value and len(value) <= 80:
                experience = value
                break

    skills: list[str] = []
    for word in _SKILL_WORDS:
        if word in skills:
            continue
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(word)}(?![A-Za-z0-9])", lowered):
            skills.append(word)

    contact, username = _extract_contacts(raw_text)
    if extra_contacts:
        merged = [item.strip() for item in extra_contacts if item and item.strip()]
        all_contacts = ([contact] if contact else []) + merged
        contact = ", ".join(dict.fromkeys(all_contacts))[:500] if all_contacts else None
        if username is None:
            for item in merged:
                candidate = item.strip().lstrip("@").lower()
                if re.fullmatch(r"[a-z][a-z0-9_]{3,31}", candidate) and candidate not in _TME_RESERVED:
                    username = candidate
                    break

    matched_terms = tuple(keywords.matched_terms) if keywords is not None else ()
    relevance = float(keywords.relevance_score) if keywords is not None else 0.0
    return ParsedJob(
        title=title,
        profession=profession,
        description=description,
        salary_min=salary.min_amount,
        salary_max=salary.max_amount,
        salary_currency=salary.currency,
        salary_raw=salary.raw,
        salary_period=salary.period,
        salary_axis_usd=salary.axis_usd,
        employment_type=employment_type,
        work_format=work_format,
        location=location,
        experience=experience,
        skills=tuple(skills),
        contact=contact,
        telegram_username=username,
        matched_keywords=matched_terms,
        relevance_score=relevance,
        normalized_text=normalized,
        text_hash=text_hash(normalized),
    )


__all__ = ["clean_inline_text", "extract_job", "normalize_text", "text_hash"]

