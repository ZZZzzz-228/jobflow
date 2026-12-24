"""Keyword matching over plain Telegram message text.

Rules are evaluated per group: a group in `any` mode matches if at least one
positive rule matches, a group in `all` mode requires every positive rule.
Negative rules exclude a message regardless of positive matches.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.engines.contracts import GroupMatch, KeywordMatchResult, KeywordRule

_WORD_CHARS = r"0-9A-Za-zА-Яа-яЁё_"
_CYRILLIC_RE = re.compile(r"[А-Яа-яЁё]")
_LATIN_RE = re.compile(r"[A-Za-z]")

# Longest-first Russian and English inflections stripped to obtain a stem.
_ENDINGS: tuple[str, ...] = tuple(
    sorted(
        {
            "ирования",
            "ировать",
            "изация",
            "ациями",
            "ениями",
            "аниями",
            "остью",
            "ующими",
            "ющая",
            "ующий",
            "ающий",
            "ющего",
            "ирован",
            "ность",
            "ности",
            "ностью",
            "ение",
            "ения",
            "ению",
            "ением",
            "ении",
            "ание",
            "ания",
            "анию",
            "анием",
            "ании",
            "ного",
            "ному",
            "ными",
            "ими",
            "ыми",
            "ами",
            "ями",
            "иях",
            "ией",
            "ию",
            "ия",
            "ие",
            "ий",
            "ый",
            "ой",
            "ей",
            "ая",
            "яя",
            "ое",
            "ее",
            "ые",
            "ую",
            "юю",
            "ых",
            "их",
            "ов",
            "ев",
            "ся",
            "ing",
            "ers",
            "ies",
            "ed",
            "es",
            "er",
            "s",
            "а",
            "я",
            "у",
            "ю",
            "е",
            "и",
            "ы",
            "о",
            "ь",
            "й",
        },
        key=len,
        reverse=True,
    )
)


def _normalize(value: str, *, case_sensitive: bool) -> str:
    cleaned = re.sub(r"\s+", " ", str(value or "").replace("\u00a0", " ")).strip()
    if case_sensitive:
        return cleaned
    return cleaned.lower().replace("ё", "е")


def _stem(word: str) -> str:
    lowered = word.lower().replace("ё", "е")
    if len(lowered) <= 4:
        return lowered
    for ending in _ENDINGS:
        if lowered.endswith(ending) and len(lowered) - len(ending) >= 4:
            return lowered[: -len(ending)]
    return lowered


def _phrase_pattern(
    phrase: str,
    *,
    case_sensitive: bool,
    whole_word: bool,
    allow_wordforms: bool,
) -> re.Pattern[str]:
    words = [part for part in _normalize(phrase, case_sensitive=case_sensitive).split(" ") if part]
    parts: list[str] = []
    for word in words:
        if allow_wordforms:
            # Match the stem followed by a known short Russian/English inflection suffix.
            endings = "|".join(re.escape(item) for item in _ENDINGS)
            parts.append(re.escape(_stem(word)) + rf"(?:{endings})?")
        else:
            parts.append(re.escape(word))
    pattern = r"\s+".join(parts)
    if whole_word:
        pattern = rf"(?<![{_WORD_CHARS}]){pattern}(?![{_WORD_CHARS}])"
    flags = 0 if case_sensitive else re.IGNORECASE
    return re.compile(pattern, flags)


def _matches_any(term: str, text: str, *, case_sensitive: bool, whole_word: bool) -> bool:
    cleaned = term.strip()
    if not cleaned or not text:
        return False
    # First try an exact phrase (no morphology) so short terms stay precise.
    exact = _phrase_pattern(cleaned, case_sensitive=case_sensitive, whole_word=True, allow_wordforms=False)
    if exact.search(text):
        return True
    if case_sensitive:
        # Morphology is lowercase-based; keep exact case-only semantics.
        return False
    # Russian/English heuristic wordforms for terms of at least four letters.
    letters = re.sub(r"[^A-Za-zА-Яа-яЁё]", "", cleaned)
    if len(letters) >= 4:
        morph = _phrase_pattern(
            cleaned, case_sensitive=case_sensitive, whole_word=whole_word, allow_wordforms=True
        )
        if morph.search(text):
            return True
    return False


def _rule_terms(rule: KeywordRule) -> list[str]:
    terms: list[str] = []
    if rule.value and str(rule.value).strip():
        terms.append(str(rule.value).strip())
    for synonym in rule.synonyms or ():
        if synonym and str(synonym).strip():
            terms.append(str(synonym).strip())
    return terms


def _group_matches(
    text: str,
    rules: Sequence[KeywordRule],
    *,
    group_id: int | None,
    group_name: str,
    match_mode: str = "any",
) -> GroupMatch:
    matched_terms: list[str] = []
    excluded_terms: list[str] = []
    total_positive = 0
    positive_hits = 0
    weight_total = 0.0
    weight_hit = 0.0

    for rule in rules:
        if not rule.is_active or not rule.group_is_active:
            continue
        if rule.language == "ru" and not _CYRILLIC_RE.search(text):
            continue
        if rule.language == "en" and _CYRILLIC_RE.search(text) and not _LATIN_RE.search(text):
            continue
        case_sensitive = bool(rule.case_sensitive)
        whole_word = bool(rule.whole_word)
        hit_term: str | None = None
        for term in _rule_terms(rule):
            if _matches_any(term, text, case_sensitive=case_sensitive, whole_word=whole_word):
                hit_term = term
                break
        if hit_term is None:
            if rule.kind != "negative":
                total_positive += 1
                weight_total += max(0.01, float(rule.weight or 1.0))
            continue
        if rule.kind == "negative":
            if hit_term not in excluded_terms:
                excluded_terms.append(hit_term)
            continue
        if hit_term not in matched_terms:
            matched_terms.append(hit_term)
        positive_hits += 1
        total_positive += 1
        weight = max(0.01, float(rule.weight or 1.0))
        weight_total += weight
        weight_hit += weight

    if excluded_terms:
        return GroupMatch(
            group_id=group_id,
            group_name=group_name,
            matched=False,
            excluded=True,
            matched_terms=tuple(matched_terms),
            excluded_terms=tuple(excluded_terms),
            score=0.0,
        )
    if total_positive == 0:
        return GroupMatch(
            group_id=group_id,
            group_name=group_name,
            matched=False,
            excluded=False,
        )
    if match_mode == "all":
        matched = positive_hits >= total_positive and total_positive > 0
    else:
        matched = positive_hits > 0
    score = weight_hit / weight_total if weight_total > 0 else 0.0
    if matched and positive_hits > 1:
        score = min(1.0, score + 0.05 * (positive_hits - 1))
    return GroupMatch(
        group_id=group_id,
        group_name=group_name,
        matched=matched,
        excluded=False,
        matched_terms=tuple(matched_terms),
        excluded_terms=(),
        score=round(max(0.0, min(1.0, score)), 4),
    )


def match_keywords(text: str, rules: Sequence[KeywordRule]) -> KeywordMatchResult:
    """Evaluate text against keyword rules grouped by `group_id`."""
    active_rules = [
        rule for rule in (rules or ()) if rule.is_active and rule.group_is_active
    ]
    if not active_rules:
        return KeywordMatchResult(matched=True, used_fallback_no_rules=True)
    content = str(text or "")
    if not content.strip():
        return KeywordMatchResult(matched=False)

    ordered: dict[int | None, list[KeywordRule]] = {}
    for rule in active_rules:
        ordered.setdefault(rule.group_id, []).append(rule)

    # Group ordering: priority ascending, then group id (stable, ungrouped last).
    group_keys = sorted(
        ordered,
        key=lambda key: (
            min((r.group_priority for r in ordered[key]), default=100),
            key is None,
            key or 0,
        ),
    )
    groups: list[GroupMatch] = []
    for key in group_keys:
        group_rules = ordered[key]
        group_name = group_rules[0].group_name or "Без группы"
        mode = group_rules[0].group_match_mode or "any"
        groups.append(
            _group_matches(content, group_rules, group_id=key, group_name=group_name, match_mode=mode)
        )

    matched_terms: list[str] = []
    excluded_terms: list[str] = []
    excluded = False
    matched_groups: list[GroupMatch] = []
    for group in groups:
        for term in group.matched_terms:
            if term not in matched_terms:
                matched_terms.append(term)
        for term in group.excluded_terms:
            if term not in excluded_terms:
                excluded_terms.append(term)
        if group.excluded:
            excluded = True
        if group.matched:
            matched_groups.append(group)

    matched = bool(matched_groups) and not excluded
    if excluded:
        matched = False
    relevance = 0.0
    if matched_groups:
        weighted_sum = 0.0
        weight_sum = 0.0
        for group in matched_groups:
            group_rules = ordered[group.group_id]
            priority = min((r.group_priority for r in group_rules), default=100)
            factor = 1.0 / (1.0 + max(0, priority) / 100.0)
            weighted_sum += group.score * factor
            weight_sum += factor
        relevance = weighted_sum / weight_sum if weight_sum else 0.0
        term_bonus = min(0.1, 0.02 * max(0, len(matched_terms) - 1))
        relevance = max(0.0, min(1.0, relevance + term_bonus))
    return KeywordMatchResult(
        matched=matched,
        excluded=excluded,
        matched_terms=tuple(matched_terms),
        excluded_terms=tuple(excluded_terms),
        relevance_score=round(relevance, 4),
        groups=tuple(groups),
        used_fallback_no_rules=False,
    )


def rule_from_keyword(keyword: Any, group: Any | None = None) -> KeywordRule:
    """Convert ORM Keyword (+ optional KeywordGroup) into a KeywordRule."""
    synonyms = getattr(keyword, "synonyms", None) or ()
    if isinstance(synonyms, str):
        synonyms = (synonyms,)
    return KeywordRule(
        value=str(getattr(keyword, "value", "") or ""),
        kind=getattr(keyword, "kind", "positive") or "positive",
        synonyms=tuple(str(item) for item in synonyms if str(item).strip()),
        language=getattr(keyword, "language", None),
        id=getattr(keyword, "id", None),
        group_id=getattr(group, "id", None) if group is not None else getattr(keyword, "group_id", None),
        group_name=str(getattr(group, "name", None) or "Без группы"),
        group_match_mode=getattr(group, "match_mode", "any") or "any",
        group_priority=int(getattr(group, "priority", 100) or 100),
        group_is_active=bool(getattr(group, "is_active", True)),
        case_sensitive=bool(getattr(keyword, "case_sensitive", False) or getattr(group, "case_sensitive", False)),
        whole_word=bool(getattr(keyword, "whole_word", False) or getattr(group, "whole_word", False)),
        is_active=bool(getattr(keyword, "is_active", True)),
        weight=float(getattr(keyword, "weight", 1.0) or 1.0),
        priority=int(getattr(keyword, "priority", 100) or 100),
    )


def default_rules() -> list[KeywordRule]:
    """Broad Russian/English job vocabulary used when a user has no own rules."""
    words = [
        "разработка",
        "разработчик",
        "developer",
        "программист",
        "python",
        "javascript",
        "java",
        "backend",
        "frontend",
        "дизайн",
        "дизайнер",
        "designer",
        "маркетинг",
        "маркетолог",
        "marketing",
        "копирайт",
        "копирайтер",
        "copywriter",
        "фриланс",
        "freelance",
        "удаленная работа",
        "remote",
        "вакансия",
        "vacancy",
        "devops",
        "аналитик",
        "analyst",
        "менеджер",
        "manager",
        "тестировщик",
        "qa",
        "seo",
        "smm",
        "поддержка",
        "support",
    ]
    return [
        KeywordRule(
            value=word,
            kind="positive",
            group_id=None,
            group_name="Базовые ключевые слова",
            group_match_mode="any",
            group_priority=100,
            weight=1.0,
            priority=100,
        )
        for word in words
    ]


async def load_rules_for_user(
    session: AsyncSession,
    user_id: int,
    *,
    group_id: int | None = None,
) -> list[KeywordRule]:
    """Load active keyword rules from active groups (plus ungrouped rules)."""
    from app.db.models import Keyword, KeywordGroup

    statement = (
        select(KeywordGroup)
        .where(KeywordGroup.user_id == user_id)
        .options(selectinload(KeywordGroup.keywords))
        .order_by(KeywordGroup.priority.asc(), KeywordGroup.id.asc())
    )
    if group_id is not None:
        statement = statement.where(KeywordGroup.id == group_id)
    groups = list((await session.execute(statement)).scalars().unique().all())

    rules: list[KeywordRule] = []
    for group in groups:
        if not group.is_active:
            continue
        for keyword in sorted(group.keywords or [], key=lambda item: (item.priority, item.id or 0)):
            if keyword.is_active:
                rules.append(rule_from_keyword(keyword, group))

    if group_id is None:
        ungrouped = list(
            (
                await session.execute(
                    select(Keyword)
                    .where(
                        Keyword.user_id == user_id,
                        Keyword.group_id.is_(None),
                        Keyword.is_active.is_(True),
                    )
                    .order_by(Keyword.priority.asc(), Keyword.id.asc())
                )
            ).scalars().all()
        )
        for keyword in ungrouped:
            rules.append(rule_from_keyword(keyword, None))
    return rules


__all__ = [
    "default_rules",
    "load_rules_for_user",
    "match_keywords",
    "rule_from_keyword",
]
