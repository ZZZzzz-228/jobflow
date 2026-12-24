"""Per-source parsing tests for catalogs, search engines and configured URLs."""

from __future__ import annotations

import httpx
import pytest

from app.engines.contracts import DiscoveredCandidate
from app.engines.discovery.catalogs import TelemetrCatalogSource, TGStatCatalogSource, TlgrmCatalogSource
from app.engines.discovery.configured import ConfiguredUrlSource
from app.engines.discovery.parsing import parse_json_feed
from app.engines.discovery.search_engines import BingSource, DuckDuckGoSource, YandexSource
from tests.test_discovery_support import (
    html_response,
    json_response,
    load_fixture,
    make_settings,
    mock_client,
)


async def test_tgstat_catalog_parses_fixture() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return html_response(load_fixture("tgstat_search.html"))

    async with mock_client(handler) as client:
        results = await TGStatCatalogSource().search("python разработка", client, 10)

    assert len(requests) == 1
    assert requests[0].url.host == "tgstat.ru"
    assert requests[0].url.path == "/search"
    assert requests[0].url.params["q"] == "python разработка"
    assert [item.username for item in results] == ["python_bulletin", "data_analysts"]

    first, second = results
    assert isinstance(first, DiscoveredCandidate)
    assert first.title == "Python Bulletin"
    assert first.link == "https://t.me/python_bulletin"
    assert first.community_type == "channel"
    assert first.participants_count == 12500
    assert first.description is not None and "Python" in first.description
    assert first.inferred_topic == "IT / разработка"
    assert first.origin == "catalog_tgstat"
    assert first.origin_url is not None and first.origin_url.startswith("https://tgstat.ru/search?q=")
    assert first.extra.get("found_url") == "https://t.me/python_bulletin"

    assert second.title == "Data Analytics Chat"
    assert second.link == "https://t.me/data_analysts"
    assert second.community_type == "group"
    assert second.participants_count == 3210
    assert second.description is not None and "аналитиков" in second.description
    assert second.inferred_topic == "IT / разработка"
    assert second.origin_url == "https://tgstat.ru/search?q=python+%D1%80%D0%B0%D0%B7%D1%80%D0%B0%D0%B1%D0%BE%D1%82%D0%BA%D0%B0"


async def test_tgstat_catalog_rejects_service_and_foreign_links() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return html_response(load_fixture("tgstat_search.html"))

    async with mock_client(handler) as client:
        results = await TGStatCatalogSource().search("python", client, 50)
    usernames = {item.username for item in results}
    assert usernames.isdisjoint({"share", "joinchat", "channel", "c", "fake_channel", "ab"})
    assert usernames == {"python_bulletin", "data_analysts"}


async def test_telemetr_catalog_parses_fixture() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "telemetr.me"
        assert request.url.params["q"] == "дизайн маркетинг"
        return html_response(load_fixture("telemetr_search.html"))

    async with mock_client(handler) as client:
        results = await TelemetrCatalogSource().search("дизайн маркетинг", client, 10)

    assert [item.username for item in results] == ["design_insights", "marketing_hub"]
    design, marketing = results
    assert design.title == "Design Insights"
    assert design.community_type == "channel"
    assert design.participants_count == 4500
    assert design.inferred_topic == "Дизайн"
    assert design.origin == "catalog_telemetr"
    assert design.origin_url is not None and design.origin_url.startswith("https://telemetr.me/search?q=")
    assert design.description is not None and "Figma" in design.description

    assert marketing.title == "Marketing Hub"
    assert marketing.link == "https://t.me/marketing_hub"
    assert marketing.community_type == "group"
    assert marketing.participants_count == 1200
    assert marketing.inferred_topic == "Маркетинг"
    assert marketing.extra.get("found_url") == "https://telemetr.me/channel/@marketing_hub"


async def test_tlgrm_catalog_parses_fixture_and_plain_channel_links() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "tlgrm.ru"
        assert request.url.params["query"] == "копирайтинг фриланс"
        return html_response(load_fixture("tlgrm_search.html"))

    async with mock_client(handler) as client:
        results = await TlgrmCatalogSource().search("копирайтинг фриланс", client, 10)

    assert [item.username for item in results] == ["copywriters_ru", "freelance_daily"]
    copywriting, freelance = results
    assert copywriting.title == "Копирайтинг и тексты"
    assert copywriting.community_type == "channel"
    assert copywriting.participants_count == 2300
    assert copywriting.inferred_topic == "Копирайтинг"
    assert copywriting.origin == "catalog_tlgrm"

    # t.me/s/<username> is Telegram's public channel preview, so the type is known from the URL.
    assert freelance.title == "Freelance Daily"
    assert freelance.link == "https://t.me/freelance_daily"
    assert freelance.community_type == "channel"
    assert freelance.participants_count is None
    assert freelance.inferred_topic == "Фриланс"
    assert all(item.username not in {"addstickers", "proxy", "favicon"} for item in results)


async def test_duckduckgo_parses_redirects_and_snippets() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "html.duckduckgo.com"
        assert request.url.path == "/html/"
        assert request.url.params["q"] == "фриланс python копирайтинг"
        return html_response(load_fixture("duckduckgo.html"))

    async with mock_client(handler) as client:
        results = await DuckDuckGoSource().search("фриланс python копирайтинг", client, 10)

    assert [item.username for item in results] == ["freelance_jobs_ru", "python_jobs_daily", "copywriting_pro"]
    freelance, python_jobs, copywriting = results

    assert freelance.title == "Фриланс вакансии — Telegram канал"
    assert freelance.link == "https://t.me/freelance_jobs_ru"
    assert freelance.community_type == "channel"
    assert freelance.participants_count == 8400
    assert freelance.origin == "search_duckduckgo"
    assert freelance.origin_url is not None and freelance.origin_url.startswith("https://html.duckduckgo.com/html/?q=")
    assert freelance.extra.get("found_url") == "https://t.me/freelance_jobs_ru"
    assert freelance.inferred_topic == "Фриланс"
    assert freelance.description is not None and "Удалённая работа" in freelance.description

    assert python_jobs.title == "Python Jobs Daily"
    assert python_jobs.community_type == "channel"
    assert python_jobs.participants_count == 15000
    assert python_jobs.inferred_topic == "IT / разработка"

    # The t.me link is mentioned only inside the snippet of an external article.
    assert copywriting.title == "Лучшие каналы для копирайтеров"
    assert copywriting.link == "https://t.me/copywriting_pro"
    assert copywriting.description is not None and "редактура" in copywriting.description
    assert copywriting.inferred_topic == "Копирайтинг"
    assert copywriting.extra.get("found_url") == "https://example.org/best-copywriting"
    assert "fake_shared" not in {item.username for item in results}


async def test_bing_parses_ck_redirects() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "www.bing.com"
        assert request.url.params["q"] == "маркетинг дизайн"
        return html_response(load_fixture("bing.html"))

    async with mock_client(handler) as client:
        results = await BingSource().search("маркетинг дизайн", client, 10)

    assert [item.username for item in results] == ["marketing_digest", "design_daily_ru"]
    marketing, design = results
    assert marketing.title == "Marketing Digest | Telegram"
    assert marketing.community_type == "channel"
    assert marketing.participants_count == 2345
    assert marketing.inferred_topic == "Маркетинг"
    assert marketing.origin == "search_bing"
    assert marketing.description is not None and "SMM" in marketing.description

    assert design.title == "Design Daily"
    assert design.link == "https://t.me/design_daily_ru"
    assert design.community_type == "group"
    assert design.participants_count == 7800
    assert design.inferred_topic == "Дизайн"
    assert design.extra.get("found_url") == "https://t.me/design_daily_ru"


async def test_yandex_parses_fixture() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "yandex.com"
        assert request.url.params["text"] == "it разработка фриланс"
        return html_response(load_fixture("yandex.html"))

    async with mock_client(handler) as client:
        results = await YandexSource().search("it разработка фриланс", client, 10)

    assert [item.username for item in results] == ["it_vacancies_ru", "freelance_exchange"]
    vacancies, freelance = results
    assert vacancies.title == "IT вакансии"
    assert vacancies.community_type == "channel"
    assert vacancies.participants_count == 24500
    assert vacancies.inferred_topic == "IT / разработка"
    assert vacancies.origin == "search_yandex"
    assert freelance.title == "Freelance Exchange"
    assert freelance.community_type == "unknown"
    assert freelance.participants_count is None
    assert freelance.inferred_topic == "Фриланс"


def test_source_url_templates_urlencode_queries() -> None:
    assert (
        TGStatCatalogSource().build_url("дизайн курс")
        == "https://tgstat.ru/search?q=%D0%B4%D0%B8%D0%B7%D0%B0%D0%B9%D0%BD+%D0%BA%D1%83%D1%80%D1%81"
    )
    assert TelemetrCatalogSource().build_url("a&b") == "https://telemetr.me/search?q=a%26b"
    assert TlgrmCatalogSource().build_url("python") == "https://tlgrm.ru/search?query=python"
    assert DuckDuckGoSource().build_url("python") == "https://html.duckduckgo.com/html/?q=python"
    assert BingSource().build_url("python") == "https://www.bing.com/search?q=python"
    assert YandexSource().build_url("python") == "https://yandex.com/search/?text=python"


@pytest.mark.parametrize(
    ("source", "search_url"),
    [
        (TGStatCatalogSource(), "https://tgstat.ru/search?q=python"),
        (TelemetrCatalogSource(), "https://telemetr.me/search?q=python"),
        (TlgrmCatalogSource(), "https://tlgrm.ru/search?query=python"),
        (DuckDuckGoSource(), "https://html.duckduckgo.com/html/?q=python"),
        (BingSource(), "https://www.bing.com/search?q=python"),
        (YandexSource(), "https://yandex.com/search/?text=python"),
    ],
)
async def test_builtin_sources_degrade_gracefully_on_errors(source, search_url: str) -> None:
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    async with mock_client(timeout_handler) as client:
        assert await source.search("python", client, 10) == []

    def connect_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    async with mock_client(connect_handler) as client:
        assert await source.search("python", client, 10) == []

    def status_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="<html><body>Service Unavailable</body></html>")

    async with mock_client(status_handler) as client:
        assert await source.search("python", client, 10) == []


@pytest.mark.parametrize(
    "source",
    [
        TGStatCatalogSource(),
        TelemetrCatalogSource(),
        TlgrmCatalogSource(),
        DuckDuckGoSource(),
        BingSource(),
        YandexSource(),
    ],
)
async def test_builtin_sources_handle_broken_html_and_empty_queries(source) -> None:
    def broken_handler(request: httpx.Request) -> httpx.Response:
        return html_response("<html><body><div class='x'><a href='https://t.me/python_jobs'")

    async with mock_client(broken_handler) as client:
        results = await source.search("python", client, 10)
        assert all(isinstance(item, DiscoveredCandidate) for item in results)
        assert [item.username for item in results] == ["python_jobs"]
        assert await source.search("   ", client, 10) == []
        assert await source.search("python", client, 0) == []


def test_configured_source_reads_urls_from_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = make_settings(
        discovery_catalog_urls=["https://catalog.example.test/search?q={query}"],
    )
    monkeypatch.setattr("app.engines.discovery.configured.get_settings", lambda: settings)
    source = ConfiguredUrlSource()
    assert source.templates() == ["https://catalog.example.test/search?q={query}"]
    assert source.build_url("дизайн") == "https://catalog.example.test/search?q=%D0%B4%D0%B8%D0%B7%D0%B0%D0%B9%D0%BD"


async def test_configured_html_url_parses_links_headings_and_descriptions() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return html_response(load_fixture("configured_catalog.html"))

    source = ConfiguredUrlSource(urls=["https://catalog.example.test/search?q={query}&lang=ru"])
    async with mock_client(handler) as client:
        results = await source.search("фриланс дизайн копирайтинг", client, 10)

    assert len(requests) == 1
    assert requests[0].url.host == "catalog.example.test"
    assert requests[0].url.params["q"] == "фриланс дизайн копирайтинг"
    assert requests[0].url.params["lang"] == "ru"
    assert "%D1%84%D1%80%D0%B8%D0%BB%D0%B0%D0%BD%D1%81" in requests[0].url.query.decode("ascii")

    assert [item.username for item in results] == ["content_makers", "design_course_ru", "freelance_space"]
    content, design, freelance = results
    assert content.title == "Content Makers"
    assert content.link == "https://t.me/content_makers"
    assert content.community_type == "group"
    assert content.participants_count == 1500
    assert content.description is not None and "копирайтеров" in content.description
    assert content.inferred_topic == "Копирайтинг"
    assert content.origin == "configured_url"
    assert content.origin_url == str(requests[0].url)

    assert design.title == "Design Course"
    assert design.community_type == "unknown"
    assert design.participants_count is None
    assert design.description is not None and "Figma" in design.description
    assert design.inferred_topic == "Дизайн"

    assert freelance.title is None
    assert freelance.description is not None and "t.me/freelance_space" in freelance.description
    assert freelance.inferred_topic == "Фриланс"
    assert freelance.participants_count is None
    assert all(
        item.username not in {"share", "joinchat", "other_fake", "channels", "fake_shared"}
        for item in results
    )


async def test_configured_url_without_placeholder_or_safe_scheme_is_skipped() -> None:
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        return json_response(load_fixture("configured_feed_list.json"))

    source = ConfiguredUrlSource(
        urls=[
            "https://catalog.example.test/static",
            "javascript:alert({query})",
            "ftp://catalog.example.test/search?q={query}",
            "https://catalog.example.test/feed?q={query}",
        ]
    )
    async with mock_client(handler) as client:
        results = await source.search("devops", client, 10)

    assert requested == ["https://catalog.example.test/feed?q=devops"]
    assert [item.username for item in results] == ["devops_notes"]


async def test_configured_json_feed_object_with_items_field() -> None:
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        return json_response(load_fixture("configured_feed.json"))

    source = ConfiguredUrlSource(urls=["https://feeds.example.test/channels?query={query}"])
    async with mock_client(handler) as client:
        results = await source.search("python дизайн", client, 10)

    assert requested == ["https://feeds.example.test/channels?query=python+%D0%B4%D0%B8%D0%B7%D0%B0%D0%B9%D0%BD"]
    assert [item.username for item in results] == ["python_experts", "design_freelance", "from_link_feed"]

    python_experts, design_freelance, from_link = results
    assert python_experts.title == "Python Experts"
    assert python_experts.link == "https://t.me/python_experts"
    assert python_experts.community_type == "supergroup"
    assert python_experts.participants_count == 3200
    assert python_experts.description == "Эксперты Python и backend-разработки"
    assert python_experts.inferred_topic == "IT / разработка"
    assert python_experts.origin == "configured_url"
    assert python_experts.origin_url == requested[0]

    assert design_freelance.title == "Design Freelance"
    assert design_freelance.community_type == "group"
    assert design_freelance.participants_count == 5600
    assert design_freelance.extra.get("found_url") == "https://t.me/design_freelance"

    assert from_link.title == "From Link Feed"
    assert from_link.community_type == "channel"
    assert from_link.participants_count == 12500

    # Duplicate python_experts: first entry wins for all present fields.
    assert python_experts.description == "Эксперты Python и backend-разработки"
    assert python_experts.community_type == "supergroup"
    assert python_experts.participants_count == 3200
    assert "share" not in {item.username for item in results}


async def test_configured_json_feed_top_level_list_is_sniffed_without_json_content_type() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=load_fixture("configured_feed_list.json"), headers={"content-type": "text/plain"})

    source = ConfiguredUrlSource(urls=["https://feeds.example.test/list?q={query}"])
    async with mock_client(handler) as client:
        results = await source.search("devops", client, 10)

    assert [item.username for item in results] == ["devops_notes"]
    item = results[0]
    assert item.title == "DevOps Notes"
    assert item.community_type == "channel"
    assert item.participants_count == 1200
    assert item.inferred_topic == "IT / разработка"
    assert item.description is not None and "Docker" in item.description


async def test_configured_source_isolates_broken_templates_and_respects_limit() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "down.example.test":
            return httpx.Response(503, text="unavailable")
        if request.url.host == "broken-json.example.test":
            return json_response("{not valid json")
        if request.url.host == "timeout.example.test":
            raise httpx.ReadTimeout("timed out", request=request)
        if request.url.path == "/html":
            return html_response(load_fixture("configured_catalog.html"))
        return json_response(load_fixture("configured_feed.json"))

    source = ConfiguredUrlSource(
        urls=[
            "https://down.example.test/search?q={query}",
            "https://timeout.example.test/search?q={query}",
            "https://broken-json.example.test/search?q={query}",
            "https://good.example.test/html?q={query}",
            "https://good.example.test/json?q={query}",
        ]
    )
    async with mock_client(handler) as client:
        all_results = await source.search("фриланс", client, 50)
        limited = await source.search("фриланс", client, 3)

    assert [item.username for item in all_results] == [
        "content_makers",
        "design_course_ru",
        "freelance_space",
        "python_experts",
        "design_freelance",
        "from_link_feed",
    ]
    assert [item.username for item in limited] == ["content_makers", "design_course_ru", "freelance_space"]


async def test_configured_source_empty_results_on_bad_payloads() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "json.example.test":
            return json_response('{"items": "not-a-list"}')
        if request.url.host == "nulls.example.test":
            return json_response("[1, null, \"text\", {}]")
        return html_response("<html><body><a href='javascript:void(0)'>x</a><a>no href</a></body></html>")

    source = ConfiguredUrlSource(
        urls=[
            "https://json.example.test/feed?q={query}",
            "https://nulls.example.test/feed?q={query}",
            "https://html.example.test/page?q={query}",
        ]
    )
    async with mock_client(handler) as client:
        assert await source.search("python", client, 10) == []
        assert await source.search("", client, 10) == []
        assert await source.search("python", client, 0) == []


def test_parse_json_feed_handles_single_object_and_invalid_input() -> None:
    single = parse_json_feed(
        {"username": "solo_channel", "title": "Solo", "type": "channel", "participants": 42},
        origin="configured_url",
        origin_url="https://feeds.example.test/solo",
        query="python",
        limit=5,
    )
    assert [item.username for item in single] == ["solo_channel"]
    assert single[0].community_type == "channel"
    assert single[0].participants_count == 42

    assert parse_json_feed("not json", origin="configured_url", origin_url=None, query="x", limit=5) == []
    assert parse_json_feed("42", origin="configured_url", origin_url=None, query="x", limit=5) == []
    assert parse_json_feed(None, origin="configured_url", origin_url=None, query="x", limit=5) == []
    assert parse_json_feed([], origin="configured_url", origin_url=None, query="x", limit=5) == []
    limited = parse_json_feed(
        [{"username": f"channel_{index}"} for index in range(10)],
        origin="configured_url",
        origin_url=None,
        query="x",
        limit=2,
    )
    assert [item.username for item in limited] == ["channel_0", "channel_1"]
