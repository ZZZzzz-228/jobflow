"""DiscoveryEngine integration tests using httpx.MockTransport and local fixtures."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from app.core.config import get_settings, reload_settings
from app.engines.contracts import DiscoveredCandidate
from app.engines.discovery import DiscoveryEngine, default_sources
from app.engines.discovery.base import DiscoverySource
from app.engines.discovery.catalogs import TGStatCatalogSource, TlgrmCatalogSource
from app.engines.discovery.configured import ConfiguredUrlSource
from app.engines.discovery.search_engines import DuckDuckGoSource, YandexSource
from tests.test_discovery_support import (
    html_response,
    json_response,
    load_fixture,
    make_settings,
    mock_client,
)


class StaticSource(DiscoverySource):
    """Test source returning fixed candidates (or raising a configured error)."""

    def __init__(
        self,
        name: str,
        candidates: list[DiscoveredCandidate] | None = None,
        *,
        error: Exception | None = None,
        delay: float = 0.0,
    ) -> None:
        self.name = name
        self._candidates = list(candidates or [])
        self._error = error
        self._delay = delay
        self.calls: list[tuple[str, int]] = []

    async def search(
        self,
        query: str,
        client: httpx.AsyncClient,
        limit: int,
    ) -> list[DiscoveredCandidate]:
        self.calls.append((query, limit))
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._error is not None:
            raise self._error
        return self._candidates[:limit]


ALL_FIXTURE_HOSTS = {
    "tgstat.ru",
    "telemetr.me",
    "tlgrm.ru",
    "html.duckduckgo.com",
    "www.bing.com",
    "yandex.com",
}

CONFIGURED_URLS = [
    "https://feeds.example.test/html?q={query}",
    "https://feeds.example.test/json?q={query}",
    "https://feeds.example.test/list?q={query}",
    "https://down.example.test/search?q={query}",
    "https://slow.example.test/search?q={query}",
    "https://status.example.test/search?q={query}",
    "https://feeds.example.test/no-placeholder",
]

EXPECTED_USERNAMES = [
    # configured_url (configured templates run first)
    "content_makers",
    "design_course_ru",
    "freelance_space",
    "python_experts",
    "design_freelance",
    "from_link_feed",
    "devops_notes",
    # public catalogs
    "python_bulletin",
    "data_analysts",
    "design_insights",
    "marketing_hub",
    "copywriters_ru",
    "freelance_daily",
    # public search engines
    "freelance_jobs_ru",
    "python_jobs_daily",
    "copywriting_pro",
    "marketing_digest",
    "design_daily_ru",
    "it_vacancies_ru",
    "freelance_exchange",
]

FULL_QUERY = "python разработка дизайн маркетинг копирайтинг фриланс"


def make_full_handler(captured: list[httpx.Request]):
    """Route every default-source request to a local fixture or a simulated failure."""

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        host = request.url.host
        if host == "tgstat.ru":
            return html_response(load_fixture("tgstat_search.html"))
        if host == "telemetr.me":
            return html_response(load_fixture("telemetr_search.html"))
        if host == "tlgrm.ru":
            return html_response(load_fixture("tlgrm_search.html"))
        if host == "html.duckduckgo.com":
            return html_response(load_fixture("duckduckgo.html"))
        if host == "www.bing.com":
            return html_response(load_fixture("bing.html"))
        if host == "yandex.com":
            return html_response(load_fixture("yandex.html"))
        if host == "feeds.example.test":
            if request.url.path == "/html":
                return html_response(load_fixture("configured_catalog.html"))
            if request.url.path == "/json":
                return json_response(load_fixture("configured_feed.json"))
            if request.url.path == "/list":
                return json_response(load_fixture("configured_feed_list.json"))
        if host == "down.example.test":
            raise httpx.ConnectError("connection refused", request=request)
        if host == "slow.example.test":
            raise httpx.ReadTimeout("timed out", request=request)
        if host == "status.example.test":
            return httpx.Response(502, text="Bad Gateway")
        raise AssertionError(f"Unexpected discovery request: {request.url}")

    return handler


def test_default_sources_cover_catalogs_search_engines_and_configured_urls() -> None:
    names = [source.name for source in default_sources()]
    assert names == [
        "configured_url",
        "catalog_tgstat",
        "catalog_telemetr",
        "catalog_tlgrm",
        "search_duckduckgo",
        "search_bing",
        "search_yandex",
    ]
    assert all(isinstance(source, DiscoverySource) for source in default_sources())


async def test_engine_disabled_flag_returns_empty_without_calling_sources(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DISCOVERY_ENABLED", "false")
    monkeypatch.setenv("DISCOVERY_CATALOG_URLS", "")
    reload_settings()
    try:
        assert get_settings().discovery_enabled is False
        source = StaticSource("static", [DiscoveredCandidate(username="python_jobs", title="Python Jobs")])
        engine = DiscoveryEngine([source])
        assert await engine.search("python") == []
        assert source.calls == []
    finally:
        monkeypatch.delenv("DISCOVERY_ENABLED")
        reload_settings()


async def test_engine_empty_query_and_non_positive_limit_return_empty() -> None:
    source = StaticSource("static", [DiscoveredCandidate(username="python_jobs")])
    engine = DiscoveryEngine([source])
    assert await engine.search("") == []
    assert await engine.search("   \t\n ") == []
    assert await engine.search("python", limit=0) == []
    assert await engine.search("python", limit=-3) == []
    assert await engine.search("python", limit=None) == []  # type: ignore[arg-type]
    assert await engine.search(None) == []  # type: ignore[arg-type]
    assert source.calls == []
    assert await DiscoveryEngine([]).search("python") == []


async def test_engine_creates_and_closes_client_with_settings_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = make_settings(discovery_request_timeout_seconds=7.5)
    monkeypatch.setattr("app.engines.discovery.engine.get_settings", lambda: settings)
    seen: list[httpx.AsyncClient] = []

    class InspectSource(DiscoverySource):
        name = "inspect"

        async def search(
            self,
            query: str,
            client: httpx.AsyncClient,
            limit: int,
        ) -> list[DiscoveredCandidate]:
            seen.append(client)
            assert client.is_closed is False
            return []

    engine = DiscoveryEngine([InspectSource()])
    assert await engine.search("python") == []
    assert len(seen) == 1
    owned_client = seen[0]
    assert owned_client.is_closed is True
    assert owned_client.timeout.connect == 7.5
    assert owned_client.timeout.read == 7.5
    user_agent = owned_client.headers.get("user-agent", "")
    assert user_agent.startswith("Mozilla/5.0")
    assert "httpx" not in user_agent.lower()


async def test_engine_does_not_close_caller_supplied_client() -> None:
    seen: list[httpx.AsyncClient] = []

    class InspectSource(DiscoverySource):
        name = "inspect"

        async def search(
            self,
            query: str,
            client: httpx.AsyncClient,
            limit: int,
        ) -> list[DiscoveredCandidate]:
            seen.append(client)
            return []

    async with mock_client(lambda request: httpx.Response(200, text="")) as client:
        engine = DiscoveryEngine([InspectSource()])
        assert await engine.search("python", client=client) == []
        assert seen == [client]
        assert client.is_closed is False


async def test_engine_isolates_source_failures_and_filters_junk() -> None:
    healthy = StaticSource(
        "healthy",
        [
            DiscoveredCandidate(
                username="Python_Jobs",
                title="Python Jobs",
                description="Вакансии Python",
                community_type="channel",
                participants_count=1200,
                origin="healthy",
                origin_url="https://healthy.example/catalog",
            )
        ],
    )
    exploding = StaticSource("exploding", error=RuntimeError("parser blew up"))
    timing_out = StaticSource("timing_out", error=httpx.ReadTimeout("timed out"))
    network_down = StaticSource("network_down", error=httpx.ConnectError("refused"))
    slow_healthy = StaticSource(
        "slow_healthy",
        [DiscoveredCandidate(username="design_daily", title="Design Daily", community_type="channel")],
        delay=0.02,
    )

    class JunkSource(DiscoverySource):
        name = "junk"

        async def search(
            self,
            query: str,
            client: httpx.AsyncClient,
            limit: int,
        ) -> list[DiscoveredCandidate]:
            return [
                DiscoveredCandidate(username="share"),
                DiscoveredCandidate(username="joinchat"),
                DiscoveredCandidate(username="ab"),
                DiscoveredCandidate(username="bad-name"),
                DiscoveredCandidate(username="channel"),
                DiscoveredCandidate(username="https://example.org/not_telegram"),
                "not-a-candidate",  # type: ignore[list-item]
                DiscoveredCandidate(username="Good_Channel_1", origin="junk"),
            ]

    engine = DiscoveryEngine([exploding, timing_out, healthy, network_down, JunkSource(), slow_healthy])
    results = await engine.search("python дизайн", limit=10)

    assert [item.username for item in results] == ["python_jobs", "good_channel_1", "design_daily"]
    first = results[0]
    assert first.link == "https://t.me/python_jobs"
    assert first.title == "Python Jobs"
    assert first.community_type == "channel"
    assert first.participants_count == 1200
    assert first.inferred_topic == "IT / разработка"
    assert first.origin == "healthy"
    assert first.origin_url == "https://healthy.example/catalog"
    assert results[1].link == "https://t.me/good_channel_1"
    assert results[1].origin == "junk"
    assert results[2].inferred_topic == "Дизайн"


async def test_engine_deduplicates_first_wins_and_merges_missing_fields() -> None:
    first = StaticSource(
        "first",
        [
            DiscoveredCandidate(
                username="Python_Jobs",
                origin="first",
                origin_url="https://first.example/1",
            )
        ],
    )
    second = StaticSource(
        "second",
        [
            DiscoveredCandidate(
                username="python_jobs",
                title="Python Jobs",
                description="Вакансии Python",
                community_type="channel",
                participants_count=1200,
                origin="second",
                origin_url="https://second.example/2",
                extra={"b": 2},
            ),
            DiscoveredCandidate(username="design_jobs", title="Design Jobs", community_type="group", origin="second"),
        ],
    )
    third = StaticSource(
        "third",
        [
            DiscoveredCandidate(
                username="PYTHON_JOBS",
                title="Other Title",
                description="Other description",
                community_type="group",
                participants_count=9999,
                inferred_topic="Дизайн",
                origin="third",
                origin_url="https://third.example/3",
                extra={"b": 99, "c": 3},
            ),
            DiscoveredCandidate(username="design_jobs", title="Ignored Title", origin="third"),
        ],
    )

    results = await DiscoveryEngine([first, second, third]).search("python", limit=10)

    assert [item.username for item in results] == ["python_jobs", "design_jobs"]
    merged = results[0]
    assert merged.link == "https://t.me/python_jobs"
    assert merged.title == "Python Jobs"  # filled from second
    assert merged.description == "Вакансии Python"
    assert merged.community_type == "channel"  # second fills unknown; third does not override
    assert merged.participants_count == 1200  # second fills; third value ignored
    assert merged.inferred_topic == "Дизайн"  # filled from third
    assert merged.origin == "first"  # first source wins
    assert merged.origin_url == "https://first.example/1"
    assert merged.extra == {"b": 2, "c": 3}

    design = results[1]
    assert design.title == "Design Jobs"  # first non-empty title wins
    assert design.origin == "second"


async def test_engine_respects_various_limits_with_overlapping_sources() -> None:
    first = StaticSource(
        "first",
        [DiscoveredCandidate(username=f"alpha_{index}_chan") for index in range(4)],
    )
    second = StaticSource(
        "second",
        [
            DiscoveredCandidate(username="alpha_0_chan", title="Filled"),
            *[DiscoveredCandidate(username=f"beta_{index}_chan") for index in range(4)],
        ],
    )
    engine = DiscoveryEngine([first, second])

    assert [item.username for item in await engine.search("python", limit=1)] == ["alpha_0_chan"]
    limited_three = await engine.search("python", limit=3)
    assert [item.username for item in limited_three] == ["alpha_0_chan", "alpha_1_chan", "alpha_2_chan"]
    assert limited_three[0].title == "Filled"
    limited_six = await engine.search("python", limit=6)
    assert [item.username for item in limited_six] == [
        "alpha_0_chan",
        "alpha_1_chan",
        "alpha_2_chan",
        "alpha_3_chan",
        "beta_0_chan",
        "beta_1_chan",
    ]
    assert len(await engine.search("python", limit=50)) == 8
    assert first.calls == [("python", 1), ("python", 3), ("python", 6), ("python", 50)]


async def test_engine_full_search_over_all_sources_via_mock_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = make_settings(discovery_catalog_urls=CONFIGURED_URLS, discovery_request_timeout_seconds=3.0)
    monkeypatch.setattr("app.engines.discovery.engine.get_settings", lambda: settings)
    monkeypatch.setattr("app.engines.discovery.configured.get_settings", lambda: settings)
    captured: list[httpx.Request] = []

    async with mock_client(make_full_handler(captured)) as client:
        results = await DiscoveryEngine().search(FULL_QUERY, limit=100, client=client)

    assert [item.username for item in results] == EXPECTED_USERNAMES
    assert len(results) == len(set(EXPECTED_USERNAMES))
    assert all(item.link == f"https://t.me/{item.username}" for item in results)
    assert all(item.inferred_topic is not None for item in results)
    assert {item.inferred_topic for item in results} == {
        "IT / разработка",
        "Дизайн",
        "Маркетинг",
        "Копирайтинг",
        "Фриланс",
    }
    assert all(item.origin_url for item in results)
    assert all(item.username not in {"share", "joinchat", "channel", "channels", "fake_shared"} for item in results)

    by_username = {item.username: item for item in results}
    assert by_username["python_experts"].origin == "configured_url"
    assert by_username["python_experts"].origin_url.startswith("https://feeds.example.test/json?q=")
    assert by_username["python_bulletin"].origin == "catalog_tgstat"
    assert by_username["marketing_hub"].origin == "catalog_telemetr"
    assert by_username["freelance_daily"].origin == "catalog_tlgrm"
    assert by_username["python_jobs_daily"].origin == "search_duckduckgo"
    assert by_username["design_daily_ru"].origin == "search_bing"
    assert by_username["it_vacancies_ru"].origin == "search_yandex"

    requested_hosts = {request.url.host for request in captured}
    assert requested_hosts == ALL_FIXTURE_HOSTS | {
        "feeds.example.test",
        "down.example.test",
        "slow.example.test",
        "status.example.test",
    }
    for request in captured:
        if request.url.host in ALL_FIXTURE_HOSTS or request.url.host in {"feeds.example.test", "down.example.test"}:
            query_values = [
                value
                for key, value in request.url.params.multi_items()
                if key in {"q", "query", "text"}
            ]
            if query_values:
                assert query_values == [FULL_QUERY]
    assert not any(request.url.host == "feeds.example.test" and request.url.path == "/no-placeholder" for request in captured)


async def test_engine_full_search_applies_limit_and_returns_no_duplicates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = make_settings(discovery_catalog_urls=CONFIGURED_URLS, discovery_request_timeout_seconds=3.0)
    monkeypatch.setattr("app.engines.discovery.engine.get_settings", lambda: settings)
    monkeypatch.setattr("app.engines.discovery.configured.get_settings", lambda: settings)

    async with mock_client(make_full_handler([])) as client:
        three = await DiscoveryEngine().search(FULL_QUERY, limit=3, client=client)
        twenty = await DiscoveryEngine().search(FULL_QUERY, limit=20, client=client)
        one_hundred = await DiscoveryEngine().search(FULL_QUERY, limit=100, client=client)

    assert [item.username for item in three] == EXPECTED_USERNAMES[:3]
    assert [item.username for item in twenty] == EXPECTED_USERNAMES[:20]
    assert len(one_hundred) == 20


async def test_engine_survives_timeout_and_http_errors_of_individual_builtin_sources() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "tgstat.ru":
            raise httpx.ReadTimeout("tgstat timed out", request=request)
        if host == "html.duckduckgo.com":
            return httpx.Response(503, text="rate limited")
        if host == "yandex.com":
            raise httpx.ConnectError("yandex unreachable", request=request)
        if host == "tlgrm.ru":
            return html_response(load_fixture("tlgrm_search.html"))
        raise AssertionError(f"Unexpected request: {request.url}")

    engine = DiscoveryEngine([TGStatCatalogSource(), DuckDuckGoSource(), YandexSource(), TlgrmCatalogSource()])
    async with mock_client(handler) as client:
        results = await engine.search("копирайтинг фриланс", limit=10, client=client)

    assert [item.username for item in results] == ["copywriters_ru", "freelance_daily"]


async def test_engine_uses_configured_urls_from_settings_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = make_settings(discovery_catalog_urls=["https://feeds.example.test/json?q={query}"])
    monkeypatch.setattr("app.engines.discovery.engine.get_settings", lambda: settings)
    monkeypatch.setattr("app.engines.discovery.configured.get_settings", lambda: settings)
    monkeypatch.setattr(
        "app.engines.discovery.engine.default_sources",
        lambda: [ConfiguredUrlSource()],
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "feeds.example.test"
        assert request.url.params["q"] == "python"
        return json_response(load_fixture("configured_feed.json"))

    async with mock_client(handler) as client:
        results = await DiscoveryEngine().search("python", client=client)

    assert [item.username for item in results] == ["python_experts", "design_freelance", "from_link_feed"]
    assert all(item.origin == "configured_url" for item in results)


async def test_runtime_seam_exposes_working_discovery_engine() -> None:
    from app.services import runtime

    engine = runtime.get_discovery_engine()
    assert isinstance(engine, DiscoveryEngine)
    # Blank queries are rejected before any source or client is created (no network in tests).
    assert await engine.search("   ") == []
    assert await runtime.run_discovery_search("   ") == []
