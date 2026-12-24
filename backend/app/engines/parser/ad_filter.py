"""Heuristics for excluding advertising and promotional posts from vacancies.

Strong signals (statutory ad markers, ad-serving domains, invite links) reject a
post immediately. Weaker promo signals only reject a post when at least two of
them are present, so regular vacancies that merely mention advertising or
marketing are kept.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_AD_DOMAIN_RE = re.compile(
    r"(?:https?://)?(?:ya\.cc|trk\.ppdu\.ru|ppdu\.ru|l\.mts\.ru|clck\.ru|an\.yandex\.ru|ad\.yandex\.ru|admitad\.[a-z]+)/",
    re.IGNORECASE,
)
_ERID_RE = re.compile(r"(?<![A-Za-z0-9])erid\s*[:=]\s*[A-Za-z0-9_-]{4,}", re.IGNORECASE)
_INVITE_LINK_RE = re.compile(r"(?:https?://)?(?:t\.me|telegram\.me)/(?:\+|joinchat/)", re.IGNORECASE)
_AD_UTM_RE = re.compile(r"[?&](?:utm_source_tg|utm_medium=(?:seeding|cpc|banner|native|email|cpa)\b)", re.IGNORECASE)

_STRONG_SIGNALS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("erid_marker", _ERID_RE),
    ("ad_tracking_link", _AD_DOMAIN_RE),
    ("ad_utm", _AD_UTM_RE),
    ("invite_link", _INVITE_LINK_RE),
)

_WEAK_SIGNALS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("promo_code", re.compile(r"промокод", re.IGNORECASE)),
    (
        "giveaway",
        re.compile(
            r"розыгрыш|разыгрыва\w+|разыгра(?:ем|ют|ть|й)\w*|выигр(?:ай|ать|айте)\s+(?:приз|сертификат|билет)|конкурс\s+с\s+приз",
            re.IGNORECASE,
        ),
    ),
    ("prizes", re.compile(r"главный\s+приз|получить\s+приз|приятные\s+призы|\bпризы\b", re.IGNORECASE)),
    ("subscribe", re.compile(r"подпис(?:ывайся|ывайтесь|шись)\b|подпишись\b", re.IGNORECASE)),
    ("referral", re.compile(r"реферальн\w*\s+ссылк", re.IGNORECASE)),
    ("discount", re.compile(r"скидк\w*\s+\d+\s*%|рассрочк|кэшб[эе]к", re.IGNORECASE)),
    ("free_course", re.compile(r"бесплатн\w+\s+(?:курс|вебинар|марафон|урок|мини-курс|доступ)", re.IGNORECASE)),
    (
        "registration_cta",
        re.compile(
            r"регистрац\w+\s+(?:онлайн|по\s+ссылке)|подать\s+заявку|переходи\w*\s+по\s+ссылке|присоединиться\s+к\s+игре",
            re.IGNORECASE,
        ),
    ),
    (
        "easy_income",
        re.compile(
            r"(?:зарабатыва\w+|доход)\s+(?:от\s+|до\s+|более\s+|больше\s+)?\d[\d\s]*(?:тысяч|тыс\.?|₽|руб\w*)?\s+(?:в|каждый)\s+(?:день|месяц)?|на\s+карту\s+\d",
            re.IGNORECASE,
        ),
    ),
)


@dataclass(frozen=True)
class AdCheckResult:
    """Result of the advertisement heuristic."""

    is_ad: bool
    score: int
    reasons: tuple[str, ...] = ()


def detect_advertisement(text: object) -> AdCheckResult:
    """Return whether a Telegram post is an advertisement and why."""
    value = str(text or "")
    if not value.strip():
        return AdCheckResult(False, 0, ())
    strong = [name for name, pattern in _STRONG_SIGNALS if pattern.search(value)]
    if strong:
        return AdCheckResult(True, 10, tuple(strong))
    weak = [name for name, pattern in _WEAK_SIGNALS if pattern.search(value)]
    return AdCheckResult(len(weak) >= 2, len(weak), tuple(weak))


def is_advertisement(text: object) -> bool:
    return detect_advertisement(text).is_ad


__all__ = ["AdCheckResult", "detect_advertisement", "is_advertisement"]

