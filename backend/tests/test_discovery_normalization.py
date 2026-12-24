"""Username normalization, filtering heuristics and topic inference tests."""

from __future__ import annotations

import pytest

from app.engines.discovery.normalization import (
    community_type_from_url,
    extract_participants_from_text,
    extract_username_from_url,
    extract_usernames_from_text,
    infer_topic,
    is_valid_username,
    normalize_community_type,
    normalize_username,
    parse_participants,
    unwrap_redirect_url,
)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://t.me/python_jobs", "python_jobs"),
        ("https://t.me/Python_Jobs/", "python_jobs"),
        ("https://t.me/Python_Jobs/123", "python_jobs"),
        ("t.me/python_jobs/123", "python_jobs"),
        ("//t.me/python_jobs", "python_jobs"),
        ("https://www.t.me/python_jobs", "python_jobs"),
        ("https://telegram.me/python_jobs", "python_jobs"),
        ("https://t.me/s/python_jobs", "python_jobs"),
        ("https://t.me/s/python_jobs/42", "python_jobs"),
        ("https://t.me/python_jobs?start=share", "python_jobs"),
        ("tg://resolve?domain=python_jobs", "python_jobs"),
        (
            "https://duckduckgo.com/l/?uddg=https%3A%2F%2Ft.me%2Ffreelance_jobs_ru&rut=abc",
            "freelance_jobs_ru",
        ),
    ],
)
def test_extracts_username_from_telegram_urls(url: str, expected: str) -> None:
    assert extract_username_from_url(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "",
        "https://t.me/",
        "https://t.me/joinchat/AbCdEfGhIjKl",
        "https://t.me/share/url?url=https%3A%2F%2Ft.me%2Ffake_shared&text=hi",
        "https://t.me/c/123456789/45",
        "https://t.me/s",
        "https://t.me/s/",
        "https://t.me/s/share",
        "https://t.me/addstickers/Pack",
        "https://t.me/proxy?server=example.org&port=443",
        "https://t.me/boost/cryptonews",
        "https://t.me/invite/AbCdEf123",
        "https://t.me/favicon.ico",
        "https://t.me/favicon",
        "https://t.me/+AbCdEf123456",
        "https://t.me/channel",
        "https://t.me/channels",
        "https://t.me/telegram",
        "https://t.me/search",
        "https://t.me/ab",
        "https://t.me/" + "a" * 33,
        "https://t.me/bad-name",
        "https://t.me/12345_678",
        "https://example.org/t.me/python_jobs",
        "https://not-t.me/fake_channel",
        "https://tgstat.ru/channel/@python_jobs",
        "javascript:alert('https://t.me/python_jobs')",
    ],
)
def test_rejects_service_links_generic_names_and_foreign_hosts(url: str) -> None:
    assert extract_username_from_url(url) is None


def test_catalog_handle_only_allowed_for_matching_catalog_host() -> None:
    assert (
        extract_username_from_url(
            "https://tgstat.ru/channel/@python_jobs", allow_catalog_handle=True, page_host="tgstat.ru"
        )
        == "python_jobs"
    )
    assert (
        extract_username_from_url(
            "https://telegram.me/channel/@python_jobs", allow_catalog_handle=True, page_host="tgstat.ru"
        )
        is None
    )
    assert extract_username_from_url("https://tgstat.ru/channel/@share", allow_catalog_handle=True, page_host="tgstat.ru") is None
    assert extract_username_from_url("https://tgstat.ru/channel/@python_jobs", allow_catalog_handle=False) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("@Python_Jobs", "python_jobs"),
        ("  Python_Jobs  ", "python_jobs"),
        ("python_jobs", "python_jobs"),
        ("https://t.me/Python_Jobs", "python_jobs"),
        ("@share", None),
        ("chat", None),
        ("abc", None),
        ("", None),
        (None, None),
    ],
)
def test_normalize_username(raw: object, expected: str | None) -> None:
    assert normalize_username(raw) == expected


def test_is_valid_username_rules() -> None:
    assert is_valid_username("a1234")
    assert is_valid_username("python_jobs_2026")
    assert is_valid_username("a" * 32)
    assert not is_valid_username("a" * 33)
    assert not is_valid_username("a123")
    assert not is_valid_username("share")
    assert not is_valid_username("aaaaa")
    assert not is_valid_username("abc-12345")
    assert not is_valid_username("абвгд")
    assert is_valid_username("channel", reject_generic=False)


def test_extract_usernames_from_text_in_order() -> None:
    text = (
        "Подборка: t.me/Python_Jobs_1 и ещё https://t.me/Python_Jobs_1, "
        "а также t.me/share/url?url=x, t.me/joinchat/AbCdEf и telegram.me/design_daily_ru."
    )
    assert extract_usernames_from_text(text) == ["python_jobs_1", "design_daily_ru"]
    assert extract_usernames_from_text("") == []


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("channel", "channel"),
        ("Канал", "channel"),
        ("Канал · 12 345 подписчиков", "channel"),
        ("12 345 subscribers", "channel"),
        ("group", "group"),
        ("Чат аналитиков", "group"),
        ("2 100 members, 150 online", "group"),
        ("supergroup", "supergroup"),
        ("Супергруппа", "supergroup"),
        ("", "unknown"),
        (None, "unknown"),
        ("Просто описание", "unknown"),
    ],
)
def test_normalize_community_type(raw: object, expected: str) -> None:
    assert normalize_community_type(raw) == expected


def test_community_type_from_url() -> None:
    assert community_type_from_url("https://t.me/s/python_jobs") == "channel"
    assert community_type_from_url("https://t.me/python_jobs") == "unknown"
    assert community_type_from_url(None) == "unknown"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (12000, 12000),
        (0, None),
        (-5, None),
        (True, None),
        (None, None),
        (float("nan"), None),
        ("12 345", 12345),
        ("12 345 подписчиков", 12345),
        ("1,2 тыс. участников", 1200),
        ("3.2K subscribers", 3200),
        ("8.4K", 8400),
        ("1.5M members", 1500000),
        ("2,5 млн", 2500000),
        ("1 234 567", 1234567),
        ("abc", None),
        ("999999999999", None),
    ],
)
def test_parse_participants(raw: object, expected: int | None) -> None:
    assert parse_participants(raw) == expected


def test_extract_participants_from_text() -> None:
    assert extract_participants_from_text("Канал о Python · 12 500 подписчиков") == 12500
    assert extract_participants_from_text("Чат маркетологов · 1,2 тыс. участников") == 1200
    assert extract_participants_from_text("Подписчиков: 4 200") == 4200
    assert extract_participants_from_text("2 100 members, 150 online") == 2100
    assert extract_participants_from_text("Просто текст без чисел") is None
    assert extract_participants_from_text(None) is None


@pytest.mark.parametrize(
    ("query", "title", "description", "expected"),
    [
        ("работа python разработчик", None, None, "IT / разработка"),
        ("вакансии", "Python Jobs", "Django, FastAPI", "IT / разработка"),
        ("", "UI/UX дизайн", None, "Дизайн"),
        ("", "Design Course", "Уроки Figma", "Дизайн"),
        ("", "Marketing Hub", "SMM и таргет", "Маркетинг"),
        ("", "Копирайтинг и тексты", "Редактура статей", "Копирайтинг"),
        ("", "Freelance Daily", "Удалённая работа", "Фриланс"),
        ("маркетинг", "Полезные каналы", "Реклама и трафик", "Маркетинг"),
        ("что-то непонятное", "Новости", "Разное", None),
        ("", None, None, None),
    ],
)
def test_infer_topic(query: str, title: str | None, description: str | None, expected: str | None) -> None:
    assert infer_topic(query, title, description) == expected


def test_unwrap_redirect_urls() -> None:
    assert (
        unwrap_redirect_url("https://duckduckgo.com/l/?uddg=https%3A%2F%2Ft.me%2Fpython_jobs&rut=x")
        == "https://t.me/python_jobs"
    )
    assert (
        unwrap_redirect_url(
            "https://www.bing.com/ck/a?!&&p=abc&u=a1aHR0cHM6Ly90Lm1lL2Rlc2lnbl9kYWlseV9ydQ&ntb=1"
        )
        == "https://t.me/design_daily_ru"
    )
    assert unwrap_redirect_url("https://example.org/path") == "https://example.org/path"
    assert unwrap_redirect_url("https://www.bing.com/ck/a?u=not-base64!!") == "https://www.bing.com/ck/a?u=not-base64!!"
