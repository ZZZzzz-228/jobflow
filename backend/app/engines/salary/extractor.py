"""Extract a salary range, currency, period and a normalized USD/month axis.

Static FX rates are deliberately simple reference values (approximate, USD per
unit) used only for sorting and filtering. They are not live exchange rates:
RUB 0.011, EUR 1.08, KZT 0.0021, BYN 0.31, UAH 0.024, GEL 0.37, AMD 0.0026,
AZN 0.59.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

FX_TO_USD: dict[str, float] = {
    "USD": 1.0,
    "EUR": 1.08,
    "RUB": 0.011,
    "KZT": 0.0021,
    "BYN": 0.31,
    "UAH": 0.024,
    "GEL": 0.37,
    "AMD": 0.0026,
    "AZN": 0.59,
    "GBP": 1.27,
    "PLN": 0.25,
    "TRY": 0.03,
}

# Annual / daily / hourly amounts are converted to a monthly equivalent.
PERIOD_MONTH_FACTOR: dict[str, float] = {
    "hour": 160.0,
    "shift": 15.0,
    "day": 21.0,
    "week": 4.33,
    "month": 1.0,
    "year": 1.0 / 12.0,
}

_CURRENCY_PATTERNS: tuple[tuple[str, str], ...] = (
    ("USD", r"\$|usd|долл(?:ар[а-я]*)?|бакс[а-я]*"),
    ("EUR", r"€|eur|евро"),
    ("RUB", r"₽|руб(?:л[а-я]*)?\.?|rur|rub|р\.?"),
    ("KZT", r"kzt|тенге|₸"),
    ("BYN", r"byn|бел\.?\s*руб|br"),
    ("UAH", r"uah|грн\.?|гривн[а-я]*|₴"),
    ("GEL", r"gel|лари|₾"),
    ("AMD", r"amd|драм[а-я]*|֏"),
    ("AZN", r"azn|манат[а-я]*|₼"),
    ("GBP", r"gbp|£|фунт[а-я]*"),
)

_CURRENCY_RE = re.compile(
    r"(?P<usd>\$|(?<![A-Za-zА-Яа-яЁё])(?:usd|долл[а-яё]*|бакс[а-яё]*)(?![A-Za-zА-Яа-яЁё]))"
    r"|(?P<eur>€|(?<![A-Za-zА-Яа-яЁё])(?:eur|евро)(?![A-Za-zА-Яа-яЁё]))"
    r"|(?P<byn>(?<![A-Za-zА-Яа-яЁё])(?:byn|бел\.?\s*руб[а-яё]*\.?|br)(?![A-Za-zА-Яа-яЁё]))"
    r"|(?P<rub>₽|(?<![A-Za-zА-Яа-яЁё])(?:руб(?:л[а-яё]*)?\.?|rur|rub)(?![A-Za-zА-Яа-яЁё])|(?<![A-Za-zА-Яа-яЁё])р\.(?![А-Яа-яЁё]))"
    r"|(?P<kzt>₸|(?<![A-Za-zА-Яа-яЁё])(?:kzt|тенге)(?![A-Za-zА-Яа-яЁё]))"
    r"|(?P<uah>₴|(?<![A-Za-zА-Яа-яЁё])(?:uah|грн\.?|гривн[а-яё]*)(?![A-Za-zА-Яа-яЁё]))"
    r"|(?P<gel>₾|(?<![A-Za-zА-Яа-яЁё])(?:gel|лари)(?![A-Za-zА-Яа-яЁё]))"
    r"|(?P<amd>֏|(?<![A-Za-zА-Яа-яЁё])(?:amd|драм[а-яё]*)(?![A-Za-zА-Яа-яЁё]))"
    r"|(?P<azn>₼|(?<![A-Za-zА-Яа-яЁё])(?:azn|манат[а-яё]*)(?![A-Za-zА-Яа-яЁё]))"
    r"|(?P<gbp>£|(?<![A-Za-zА-Яа-яЁё])(?:gbp|фунт[а-яё]*)(?![A-Za-zА-Яа-яЁё]))",
    re.IGNORECASE,
)

_NUMBER_RE = re.compile(
    r"(?P<num>\d{1,3}(?:[ \u00a0\u202f.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
    r"(?:\s*(?P<k>k|к|тыс\.?|тысяч[а-яё]*)(?![A-Za-zА-Яа-яЁё]))?",
    re.IGNORECASE,
)

_PERIOD_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("hour", re.compile(r"(?:/\s*(?:час|ч|hour|h)(?![А-Яа-яЁёA-Za-z])|(?<![А-Яа-яЁёA-Za-z])в\s+час(?![А-Яа-яЁёA-Za-z])|(?<![А-Яа-яЁёA-Za-z])за\s+час(?![А-Яа-яЁёA-Za-z])|per\s+hour|hourly|почасов)", re.IGNORECASE)),
    ("shift", re.compile(r"(?:/\s*смен[ауы]|(?<![А-Яа-яЁёA-Za-z])в\s+смен[ауы](?![А-Яа-яЁёA-Za-z])|(?<![А-Яа-яЁёA-Za-z])за\s+смен[ауы](?![А-Яа-яЁёA-Za-z])|оплата\s+за\s+смену|per\s+shift)", re.IGNORECASE)),
    ("day", re.compile(r"(?:/\s*(?:день|дн|day|d)(?![А-Яа-яЁёA-Za-z])|(?<![А-Яа-яЁёA-Za-z])в\s+день(?![А-Яа-яЁёA-Za-z])|(?<![А-Яа-яЁёA-Za-z])за\s+день(?![А-Яа-яЁёA-Za-z])|per\s+day|daily|(?<![А-Яа-яЁёA-Za-z])в\s+сутки|за\s+сутки)", re.IGNORECASE)),
    ("week", re.compile(r"(?:/\s*(?:нед[А-Яа-яЁё]*|week)|(?<![А-Яа-яЁёA-Za-z])в\s+недел[юи](?![А-Яа-яЁёA-Za-z])|(?<![А-Яа-яЁёA-Za-z])за\s+недел[юи](?![А-Яа-яЁёA-Za-z])|per\s+week|weekly)", re.IGNORECASE)),
    ("year", re.compile(r"(?:/\s*год|(?<![А-Яа-яЁёA-Za-z])в\s+год(?![А-Яа-яЁёA-Za-z])|(?<![А-Яа-яЁёA-Za-z])за\s+год(?![А-Яа-яЁёA-Za-z])|(?<![А-Яа-яЁёA-Za-z])год(?![А-Яа-яЁёA-Za-z])|(?<![А-Яа-яЁёA-Za-z])годов(?:ой|ая)(?![А-Яа-яЁёA-Za-z])|ежегодн|per\s+year|yearly|annual|annum|в\s+месяц\s*[x×]\s*12)", re.IGNORECASE)),
    ("month", re.compile(r"(?:(?<![А-Яа-яЁёA-Za-z])в\s+месяц(?![А-Яа-яЁёA-Za-z])|(?<![А-Яа-яЁёA-Za-z])в\s+мес\.?(?![А-Яа-яЁёA-Za-z])|/\s*мес(?:яц|\.)?(?![А-Яа-яЁёA-Za-z])|(?<![А-Яа-яЁёA-Za-z])за\s+месяц(?![А-Яа-яЁёA-Za-z])|per\s+month|monthly|/\s*month|/\s*m(?![А-Яа-яЁёA-Za-z])|(?<![А-Яа-яЁёA-Za-z])в\s+м(?![А-Яа-яЁёA-Za-z]))", re.IGNORECASE)),
    ("project", re.compile(r"(?:за\s+проект|/\s*проект|per\s+project|project)", re.IGNORECASE)),
)

_WORD_BOUNDARY = r"[0-9A-Za-zА-Яа-яЁё]"
# Split into sentences/lines, but not at abbreviations like "тыс." or "руб.".
_SEGMENT_SPLIT_RE = re.compile(r"[\n;]|(?<=[.!?])\s+(?=[А-ЯЁA-Z])")


@dataclass(frozen=True)
class SalaryRange:
    """Extracted salary with a normalized monthly USD sorting axis."""

    raw: str | None = None
    min_amount: float | None = None
    max_amount: float | None = None
    currency: str | None = None
    period: str | None = None
    axis_usd: float | None = None


def _parse_number(raw: str, multiplier_suffix: str | None) -> float | None:
    text = raw.replace("\u00a0", "").replace("\u202f", "").replace(" ", "")
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        parts = text.split(",")
        if len(parts[-1]) == 3:
            text = text.replace(",", "")
        else:
            text = text.replace(",", ".")
    elif "." in text:
        parts = text.split(".")
        if len(parts) > 2 or (len(parts) == 2 and len(parts[-1]) == 3):
            text = text.replace(".", "")
    try:
        value = float(text)
    except ValueError:
        return None
    if multiplier_suffix:
        value *= 1000.0
    return value


def _detect_currency(text: str) -> tuple[str | None, tuple[int, int] | None]:
    match = _CURRENCY_RE.search(text)
    if not match:
        return None, None
    group = match.lastgroup or ""
    return {
        "usd": "USD",
        "eur": "EUR",
        "rub": "RUB",
        "kzt": "KZT",
        "byn": "BYN",
        "uah": "UAH",
        "gel": "GEL",
        "amd": "AMD",
        "azn": "AZN",
        "gbp": "GBP",
    }.get(group), match.span()


def _detect_period(text: str) -> str | None:
    for period, pattern in _PERIOD_PATTERNS:
        if pattern.search(text):
            return period
    return None


_LINK_MARKUP_RE = re.compile(
    r"!?\[([^\[\]]*)\]\(\s*(?:https?://|www\.|t\.me/|tg://)[^)]*\)?",
    re.IGNORECASE,
)
_BARE_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_MARKUP_RE = re.compile(r"\*\*|__|~~|\x60+")
_RANGE_GAP_RE = re.compile(r"\s*(?:[-–—]|до|по)\s*", re.IGNORECASE)


def _strip_service_markup(text: str) -> str:
    """Drop links, URLs and markdown markers before looking for amounts."""
    value = str(text or "")
    for _ in range(4):
        updated = _LINK_MARKUP_RE.sub(r"\1", value)
        if updated == value:
            break
        value = updated
    value = re.sub(r"\]\(\s*(?:https?://|www\.|t\.me/)[^)]*\)?", " ", value, flags=re.IGNORECASE)
    value = _BARE_URL_RE.sub(" ", value)
    value = _MARKUP_RE.sub("", value)
    value = value.replace("\u00a0", " ").replace("\u202f", " ").replace("ё", "е").replace("Ё", "Е")
    return re.sub(r"\s+", " ", value).strip()


def _select_amounts(
    analysis: str,
    numbers: list[tuple[float, int, int]],
    currency_span: tuple[int, int],
) -> list[tuple[float, int, int]]:
    """Pick the number nearest to the currency plus an adjacent range endpoint."""
    cur_start, cur_end = currency_span

    def distance(item: tuple[float, int, int]) -> int:
        _, start, end = item
        if end <= cur_start:
            return cur_start - end
        if start >= cur_end:
            return start - cur_end
        return 0

    nearest_idx = min(range(len(numbers)), key=lambda index: distance(numbers[index]))
    chosen = {nearest_idx}
    for neighbor in (nearest_idx - 1, nearest_idx + 1):
        if 0 <= neighbor < len(numbers):
            left, right = sorted((numbers[nearest_idx], numbers[neighbor]), key=lambda item: item[1])
            if _RANGE_GAP_RE.fullmatch(analysis[left[2] : right[1]]):
                chosen.add(neighbor)
                break
    return [numbers[index] for index in sorted(chosen)]


def _build_raw(
    analysis: str,
    amounts: list[tuple[float, int, int]],
    currency_span: tuple[int, int],
) -> str:
    """Slice the clean salary fragment (amounts + currency, optional leading от/до)."""
    start = min([currency_span[0], *(item[1] for item in amounts)])
    end = max([currency_span[1], *(item[2] for item in amounts)])
    prefix_start = max(0, start - 10)
    prefix = analysis[prefix_start:start]
    prefix_match = re.search(r"(?:^|[\s(—–\-•*])((?:от|до)\s+)$", prefix, re.IGNORECASE)
    if prefix_match:
        start = prefix_start + prefix_match.start(1)
    raw = analysis[start:end].strip(" ,;—–-|()")
    return re.sub(r"\s+", " ", raw)[:255].rstrip()


def _numbers_in(segment: str) -> list[tuple[float, int, int]]:
    found: list[tuple[float, int, int]] = []
    for match in _NUMBER_RE.finditer(segment):
        raw_num = match.group("num")
        suffix = match.group("k")
        # Avoid matching a bare year or phone-like digit runs as salary.
        start, end = match.span()
        before = segment[start - 1] if start > 0 else ""
        after = segment[end] if end < len(segment) else ""
        if before in {"+", "-"} and end - start >= 10:
            continue
        if before == "#":
            continue
        if after == "%":
            continue
        value = _parse_number(raw_num, suffix)
        if value is None:
            continue
        if not suffix and 1900 <= value <= 2100 and len(raw_num) == 4 and "." not in raw_num and "," not in raw_num:
            # Probably a year like 2024/2025 unless currency context says otherwise.
            tail = segment[end : end + 12]
            if re.match(r"\s*(?:год|г\.|year)", tail, re.IGNORECASE):
                continue
        if value <= 0 or value > 1_000_000_000:
            continue
        found.append((value, start, end))
    return found


def _axis_usd(
    min_amount: float | None,
    max_amount: float | None,
    currency: str | None,
    period: str | None,
) -> float | None:
    if currency not in FX_TO_USD:
        return None
    amounts = [value for value in (min_amount, max_amount) if value is not None]
    if not amounts:
        return None
    average = sum(amounts) / len(amounts)
    usd = average * FX_TO_USD[currency]
    factor = PERIOD_MONTH_FACTOR.get(period or "month", 1.0)
    if period == "project":
        factor = 1.0
    result = usd * factor
    return round(result, 2) if result > 0 else None


def extract_salary(text: str) -> SalaryRange:
    """Find the first salary-like fragment and return a structured range."""
    if not isinstance(text, str) or not text.strip():
        return SalaryRange()
    for segment in _SEGMENT_SPLIT_RE.split(text):
        if not segment.strip():
            continue
        analysis = _strip_service_markup(segment)
        if not analysis:
            continue
        currency, currency_span = _detect_currency(analysis)
        if currency is None or currency_span is None:
            continue
        numbers = _numbers_in(analysis)
        if not numbers:
            continue
        amounts = _select_amounts(analysis, numbers, currency_span)
        if not amounts:
            continue
        values = [item[0] for item in amounts]
        has_short_suffix = re.search(r"\d\s*(?:k|к|тыс)", analysis, re.IGNORECASE) is not None
        if len(values) == 2 and has_short_suffix and values[0] < 1000 <= values[1]:
            # "200-300 тыс." / "100k-150k": both ends share the thousands suffix.
            values = [values[0] * 1000.0, values[1]]
        if len(values) == 1:
            min_amount = max_amount = values[0]
        else:
            min_amount, max_amount = min(values), max(values)
        period = _detect_period(analysis)
        raw = _build_raw(analysis, amounts, currency_span)
        axis = _axis_usd(min_amount, max_amount, currency, period)
        return SalaryRange(
            raw=raw or None,
            min_amount=float(min_amount),
            max_amount=float(max_amount),
            currency=currency,
            period=period,
            axis_usd=axis,
        )
    return SalaryRange()


__all__ = ["FX_TO_USD", "PERIOD_MONTH_FACTOR", "SalaryRange", "extract_salary"]
