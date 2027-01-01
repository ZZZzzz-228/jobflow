"""Generate Apache JMeter 5.6.3 test plans for the JobFlow load test.

All plans target the public Tailscale Funnel origin. Tokens are read from CSV
files produced by prepare_users.py; secrets are never embedded in JMX files.
"""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
OUT_DIR = BASE_DIR / "plans"
OUT_DIR.mkdir(exist_ok=True)
HOST = "karen.tail213017.ts.net"
PORT = "8443"
PROTOCOL = "https"
TIMEOUT = "30000"
CONNECT_TIMEOUT = "10000"


def prop(name: str, value: str) -> str:
    return f'<stringProp name="{name}">{escape(str(value))}</stringProp>'


def bool_prop(name: str, value: bool) -> str:
    return f'<boolProp name="{name}">{"true" if value else "false"}</boolProp>'


def wrap_child(element: str) -> str:
    """A thread-group child is either a leaf element or an element followed by its own hashTree."""
    if "<hashTree>" in element:
        return element
    return element + "<hashTree/>"


def header_manager(extra_headers=None, use_bearer=True, use_xff=True) -> str:
    headers = []
    if use_bearer:
        headers.append(("Authorization", "Bearer " + "${access_token}"))
    if use_xff:
        headers.append(("X-Forwarded-For", "10.20." + "${__threadNum}" + "." + "${__Random(1,254)}"))
    headers.append(("Accept", "application/json"))
    for name, value in extra_headers or []:
        headers.append((name, value))
    items = "".join(
        '<elementProp name="" elementType="Header">'
        + prop("Header.name", name) + prop("Header.value", value) + "</elementProp>"
        for name, value in headers
    )
    return (
        '<HeaderManager guiclass="HeaderPanel" testclass="HeaderManager" testname="HTTP Headers">'
        f'<collectionProp name="HeaderManager.headers">{items}</collectionProp></HeaderManager>'
    )


def response_assertion(testname: str, codes) -> str:
    code_string = "".join(f'<stringProp name="">{c}</stringProp>' for c in codes)
    return (
        '<ResponseAssertion guiclass="AssertionGui" testclass="ResponseAssertion" '
        f'testname="{escape(testname)}">'
        '<collectionProp name="Asserion.test_strings"/>'
        f'<stringProp name="Assertion.custom_message">Expected HTTP {", ".join(codes)}</stringProp>'
        '<stringProp name="Assertion.test_field">Assertion.response_code</stringProp>'
        + bool_prop("Assertion.assume_success", False)
        + '<intProp name="Assertion.test_type">8</intProp>'
        f'<collectionProp name="Asserion.test_codes">{code_string}</collectionProp>'
        '</ResponseAssertion>'
    )


def http_sampler(name: str, path: str, method: str = "GET", body=None,
                 content_type=None, codes=None, use_bearer=True, use_xff=True,
                 follow_redirects=True, extra_headers=None,
                 post_processors: str = "") -> str:
    if body is not None:
        args_xml = prop("Argument.value", body) + prop("Argument.metadata", "=")
        body_block = bool_prop("HTTPSampler.postBodyRaw", True) if content_type else ""
    else:
        args_xml = ""
        body_block = ""
    sampler = (
        '<HTTPSamplerProxy guiclass="HttpTestSampleGui" testclass="HTTPSamplerProxy" '
        f'testname="{escape(name)}">'
        '<elementProp name="HTTPsampler.Arguments" elementType="Arguments">'
        f'<collectionProp name="Arguments.arguments">{args_xml}</collectionProp></elementProp>'
        + body_block
        + prop("HTTPSampler.domain", HOST)
        + prop("HTTPSampler.port", PORT)
        + prop("HTTPSampler.protocol", PROTOCOL)
        + prop("HTTPSampler.contentEncoding", "UTF-8")
        + prop("HTTPSampler.path", path)
        + prop("HTTPSampler.method", method)
        + bool_prop("HTTPSampler.follow_redirects", follow_redirects)
        + bool_prop("HTTPSampler.auto_redirects", False)
        + bool_prop("HTTPSampler.use_keepalive", True)
        + bool_prop("HTTPSampler.DO_MULTIPART_POST", False)
        + prop("HTTPSampler.embedded_url_re", "")
        + prop("HTTPSampler.connect_timeout", CONNECT_TIMEOUT)
        + prop("HTTPSampler.response_timeout", TIMEOUT)
        + "</HTTPSamplerProxy>"
    )
    children = []
    if content_type:
        children.append(header_manager([("Content-Type", content_type)], use_bearer=use_bearer, use_xff=use_xff))
    else:
        children.append(header_manager(extra_headers=extra_headers, use_bearer=use_bearer, use_xff=use_xff))
    if codes:
        children.append(response_assertion("HTTP " + "/".join(codes), codes))
    if post_processors:
        children.append(post_processors)
    return sampler + "<hashTree>" + "".join(child + "<hashTree/>" for child in children) + "</hashTree>"


def json_extractor(var_name: str, expression: str, default: str = "") -> str:
    return (
        '<JSONPostProcessor guiclass="JSONPostProcessorGui" testclass="JSONPostProcessor" '
        'testname="Extract ' + escape(var_name) + '">'
        '<stringProp name="JSONPostProcessor.referenceNames">' + escape(var_name) + "</stringProp>"
        '<stringProp name="JSONPostProcessor.jsonPathExprs">' + escape(expression) + "</stringProp>"
        '<stringProp name="JSONPostProcessor.match_numbers">1</stringProp>'
        '<stringProp name="JSONPostProcessor.defaultValues">' + escape(default) + "</stringProp>"
        '<boolProp name="JSONPostProcessor.compute_concat">false</boolProp>'
        "</JSONPostProcessor>"
    )


def header_csv(path: str, variables: str, delimiter: str = ",") -> str:
    return (
        '<CSVDataSet guiclass="TestBeanGUI" testclass="CSVDataSet" testname="CSV Data Set Config">'
        '<stringProp name="delimiter">' + escape(delimiter) + "</stringProp>"
        '<stringProp name="fileEncoding">UTF-8</stringProp>'
        '<stringProp name="filename">' + escape(path) + "</stringProp>"
        '<stringProp name="variableNames">' + escape(variables) + "</stringProp>"
        '<boolProp name="ignoreFirstLine">true</boolProp>'
        '<boolProp name="quotedData">false</boolProp>'
        '<boolProp name="recycle">true</boolProp>'
        '<boolProp name="stopThread">false</boolProp>'
        '<stringProp name="shareMode">shareMode.all</stringProp>'
        "</CSVDataSet>"
    )


def constant_timer(ms: int) -> str:
    return (
        '<ConstantTimer guiclass="ConstantTimerGui" testclass="ConstantTimer" testname="Think time">'
        '<stringProp name="ConstantTimer.delay">' + str(ms) + "</stringProp>"
        "</ConstantTimer>"
    )


def thread_group(name: str, threads: int, ramp: int, duration: int, children,
                 delay: int = 0, loops: int = -1, scheduler: bool = True) -> str:
    tg = (
        '<ThreadGroup guiclass="ThreadGroupGui" testclass="ThreadGroup" '
        f'testname="{escape(name)}">'
        + prop("ThreadGroup.on_sample_error", "continue")
        + '<elementProp name="ThreadGroup.main_controller" elementType="LoopController" guiclass="LoopControlPanel" testclass="LoopController">'
        + bool_prop("LoopController.continue_forever", loops == -1)
        + prop("LoopController.loops", loops if loops != -1 else -1)
        + "</elementProp>"
        + prop("ThreadGroup.num_threads", threads)
        + prop("ThreadGroup.ramp_time", ramp)
        + bool_prop("ThreadGroup.scheduler", scheduler)
        + prop("ThreadGroup.duration", duration)
        + prop("ThreadGroup.delay", delay)
        + "</ThreadGroup>"
    )
    return tg + "<hashTree>" + "".join(wrap_child(child) for child in children) + "</hashTree>"


def test_plan(name: str, children) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<jmeterTestPlan version="1.2" properties="5.0" jmeter="5.6.3">'
        "<hashTree>"
        '<TestPlan guiclass="TestPlanGui" testclass="TestPlan" testname="' + escape(name) + '">'
        + prop("TestPlan.comments", "Generated for JobFlow load testing. Target: https://" + HOST + ":" + PORT)
        + bool_prop("TestPlan.functional_mode", False)
        + bool_prop("TestPlan.serialize_threadgroups", False)
        + '<elementProp name="TestPlan.user_defined_variables" elementType="Arguments" guiclass="ArgumentsPanel" testclass="Arguments">'
        + '<collectionProp name="Arguments.arguments"/>'
        + "</elementProp>"
        + prop("TestPlan.user_define_classpath", "")
        + "</TestPlan>"
        + "<hashTree>" + "".join(children) + "</hashTree>"
        + "</hashTree></jmeterTestPlan>"
    )


def write(name: str, content: str) -> None:
    (OUT_DIR / name).write_text(content, encoding="utf-8")
    print("wrote", name)


def admin_csv() -> str:
    return header_csv(str(DATA_DIR / "admin_tokens.csv"), "access_token,refresh_token", delimiter="\t")


def users_csv() -> str:
    return header_csv(str(DATA_DIR / "users.csv"), "email,password,access_token", delimiter="\t")


def browser_page(name: str, path: str) -> str:
    return http_sampler(name, path, codes=["200"], use_bearer=False)


def api_get(name: str, path: str, codes=None) -> str:
    return http_sampler(name, path, codes=codes or ["200"], use_bearer=True)


def build_smoke() -> str:
    children = [
        browser_page("SPA /login", "/login"),
        api_get("GET /api/auth/providers", "/api/auth/providers", ["200"]),
        api_get("GET /api/health", "/api/health", ["200"]),
        admin_csv(),
        constant_timer(100),
        api_get("GET /api/jobs (page=1, page_size=50)", "/api/jobs?page=1&page_size=50"),
        api_get("GET /api/jobs?q=менеджер", "/api/jobs?q=%D0%BC%D0%B5%D0%BD%D0%B5%D0%B4%D0%B6%D0%B5%D1%80&page=1&page_size=50"),
        api_get("GET /api/jobs/1", "/api/jobs/1"),
        api_get("GET /api/statistics?days=14", "/api/statistics?days=14"),
        api_get("GET /api/sources", "/api/sources"),
        api_get("GET /api/auth/me", "/api/auth/me"),
    ]
    tg = thread_group("Smoke (1 пользователь, 1 итерация)", 1, 1, 30, children, loops=1, scheduler=False)
    return test_plan("JobFlow - Smoke Test", [tg])


def mixed_profile(include_export: bool = True):
    requests = [
        api_get("GET /api/jobs (page 1, size 50)", "/api/jobs?page=1&page_size=50"),
        api_get("GET /api/jobs?q=менеджер", "/api/jobs?q=%D0%BC%D0%B5%D0%BD%D0%B5%D0%B4%D0%B6%D0%B5%D1%80&page=1&page_size=50"),
        api_get("GET /api/jobs?q=разработчик&work_format=remote&salary_min=50000&currency=RUB&sort=salary_axis_usd",
                "/api/jobs?q=%D1%80%D0%B0%D0%B7%D1%80%D0%B0%D0%B1%D0%BE%D1%82%D1%87%D0%B8%D0%BA&work_format=remote&salary_min=50000&currency=RUB&sort=salary_axis_usd&page=1&page_size=50"),
        api_get("GET /api/jobs (sort salary_axis_usd desc, page 2)",
                "/api/jobs?sort=salary_axis_usd&order=desc&page=2&page_size=50"),
        api_get("GET /api/jobs?source_id=5&only_new=true", "/api/jobs?source_id=5&only_new=true&page=1&page_size=50"),
        api_get("GET /api/jobs?location=москва", "/api/jobs?location=%D0%BC%D0%BE%D1%81%D0%BA%D0%B2%D0%B0&page=1&page_size=50"),
        api_get("GET /api/jobs/1", "/api/jobs/1"),
        api_get("GET /api/jobs/42", "/api/jobs/42"),
        api_get("GET /api/jobs/120", "/api/jobs/120"),
        api_get("GET /api/jobs/200", "/api/jobs/200"),
        api_get("GET /api/statistics?days=14", "/api/statistics?days=14"),
        api_get("GET /api/statistics/dashboard?days=7", "/api/statistics/dashboard?days=7"),
        api_get("GET /api/sources", "/api/sources"),
        api_get("GET /api/auth/me", "/api/auth/me"),
        api_get("GET /api/settings", "/api/settings"),
    ]
    if include_export:
        requests.append(api_get("GET /api/jobs/export", "/api/jobs/export"))
    return requests


def build_load() -> str:
    children = [admin_csv(), constant_timer(250), *mixed_profile(include_export=True)]
    tg = thread_group("Load (50 VU, ramp 30s, 120s)", 50, 30, 120, children)
    return test_plan("JobFlow - Load Test", [tg])


def build_stress() -> str:
    children = [admin_csv(), constant_timer(100), *mixed_profile(include_export=False)]
    tg = thread_group("Stress (150 VU, ramp 60s, 120s)", 150, 60, 120, children)
    return test_plan("JobFlow - Stress Test", [tg])


def build_spike() -> str:
    children = [admin_csv(), constant_timer(50), *mixed_profile(include_export=False)]
    spike = thread_group("Spike (200 VU, ramp 3s, 40s)", 200, 3, 40, children)
    recovery = thread_group("Recovery (5 VU, ramp 1s, 30s, delay 42s)", 5, 1, 30, [
        admin_csv(),
        constant_timer(500),
        *mixed_profile(include_export=False),
    ], delay=42)
    return test_plan("JobFlow - Spike Test", [spike, recovery])


def build_mass_auth() -> str:
    login_body = '{"email":"' + "${email}" + '","password":"' + "${password}" + '"}'
    login_tg = thread_group(
        "Mass login (60 VU, ramp 55s)", 60, 55, 75,
        [
            users_csv(),
            http_sampler("POST /api/auth/login", "/api/auth/login", method="POST", body=login_body,
                         content_type="application/json", codes=["200"], use_bearer=False),
            constant_timer(500),
            api_get("GET /api/auth/me after login", "/api/auth/me"),
        ],
        loops=1, scheduler=True,
    )
    register_body = ('{"email":"load.reg' + "${__threadNum}" + '@jobflow-load.ru","password":"JfLoad!2026#test",'
                     '"username":"load_reg_' + "${__threadNum}" + '"}')
    register_tg = thread_group(
        "Mass registration (10 VU, ramp 10s)", 10, 10, 60,
        [
            http_sampler("POST /api/auth/register", "/api/auth/register", method="POST", body=register_body,
                         content_type="application/json", codes=["202"], use_bearer=False),
            constant_timer(500),
        ],
        loops=1, scheduler=True,
    )
    return test_plan("JobFlow - Mass Auth", [login_tg, register_tg])


def build_heavy_search() -> str:
    heavy = [
        ("Поиск: менеджер (ILIKE по 4 полям)", "/api/jobs?q=%D0%BC%D0%B5%D0%BD%D0%B5%D0%B4%D0%B6%D0%B5%D1%80&page=1&page_size=200"),
        ("Поиск: разработчик + remote + зарплата от 50 000 RUB + сортировка по USD",
         "/api/jobs?q=%D1%80%D0%B0%D0%B7%D1%80%D0%B0%D0%B1%D0%BE%D1%82%D1%87%D0%B8%D0%BA&work_format=remote&salary_min=50000&currency=RUB&sort=salary_axis_usd&page=1&page_size=200"),
        ("Поиск: python + гибрид + зарплата 30 000-200 000 + сортировка по зарплате",
         "/api/jobs?q=python&work_format=hybrid&salary_min=30000&salary_max=200000&sort=salary_min&order=desc&page=1&page_size=200"),
        ("Поиск: дизайн + источник 1 + сортировка по релевантности",
         "/api/jobs?q=%D0%B4%D0%B8%D0%B7%D0%B0%D0%B9%D0%BD&source_id=1&sort=relevance_score&order=desc&page=1&page_size=200"),
        ("Фильтр: Москва + только новые + сортировка по дате",
         "/api/jobs?location=%D0%9C%D0%BE%D1%81%D0%BA%D0%B2%D0%B0&only_new=true&sort=published_at&order=desc&page=1&page_size=200"),
        ("Фильтр: remote + RUB + зарплата от 50 000 + источник 5",
         "/api/jobs?work_format=remote&currency=RUB&salary_min=50000&source_id=5&sort=salary_axis_usd&page=1&page_size=200"),
        ("Тяжёлый комбинированный: q=менеджер + remote + RUB + зарплата + дата + сортировка",
         "/api/jobs?q=%D0%BC%D0%B5%D0%BD%D0%B5%D0%B4%D0%B6%D0%B5%D1%80&work_format=remote&currency=RUB&salary_min=50000&date_from=2026-01-01&sort=salary_axis_usd&order=desc&page=1&page_size=200"),
        ("Глубокая пагинация: page=5, page_size=200",
         "/api/jobs?page=5&page_size=200&sort=created_at&order=desc"),
        ("Поиск без индексов: q=java (ILIKE)", "/api/jobs?q=java&page=1&page_size=200"),
        ("Поиск без индексов: q=менеджер + сортировка по зарплате",
         "/api/jobs?q=%D0%BC%D0%B5%D0%BD%D0%B5%D0%B4%D0%B6%D0%B5%D1%80&sort=salary_min&order=desc&page=1&page_size=200"),
        ("Ключевое слово: keyword=менеджер",
         "/api/jobs?keyword=%D0%BC%D0%B5%D0%BD%D0%B5%D0%B4%D0%B6%D0%B5%D1%80&page=1&page_size=200"),
        ("Экспорт CSV: /api/jobs/export", "/api/jobs/export"),
    ]
    children = [admin_csv(), constant_timer(100)]
    children += [api_get(name, path) for name, path in heavy]
    tg = thread_group("Heavy search (60 VU, ramp 30s, 120s)", 60, 30, 120, children)
    return test_plan("JobFlow - Heavy Search & Filter", [tg])


def build_journey() -> str:
    children = [
        users_csv(),
        browser_page("SPA /login", "/login"),
        http_sampler("POST /api/auth/login", "/api/auth/login", method="POST",
                     body='{"email":"' + "${email}" + '","password":"' + "${password}" + '"}',
                     content_type="application/json", codes=["200"], use_bearer=False,
                     post_processors=json_extractor("access_token", "$.access_token")),
        constant_timer(300),
        api_get("GET /api/jobs (page 1)", "/api/jobs?page=1&page_size=50"),
        api_get("GET /api/jobs?q=менеджер", "/api/jobs?q=%D0%BC%D0%B5%D0%BD%D0%B5%D0%B4%D0%B6%D0%B5%D1%80&page=1&page_size=50"),
        api_get("GET /api/jobs?work_format=remote&sort=salary_axis_usd", "/api/jobs?work_format=remote&sort=salary_axis_usd&page=1&page_size=50"),
        http_sampler("GET /api/jobs/101 (open card)", "/api/jobs/101", codes=["200"]),
        http_sampler("POST /api/jobs/101/favorite", "/api/jobs/101/favorite", method="POST", codes=["200"]),
        http_sampler("DELETE /api/jobs/101/favorite", "/api/jobs/101/favorite", method="DELETE", codes=["200"]),
        http_sampler("POST /api/jobs/102/hidden", "/api/jobs/102/hidden", method="POST", codes=["200"]),
        http_sampler("DELETE /api/jobs/102/hidden", "/api/jobs/102/hidden", method="DELETE", codes=["200"]),
        http_sampler("POST /api/jobs/103/activity/opened", "/api/jobs/103/activity/opened", method="POST", codes=["200"]),
        http_sampler("POST /api/jobs/103/activity/applied", "/api/jobs/103/activity/applied", method="POST", codes=["200"]),
        http_sampler("POST /api/jobs/103/activity/undo", "/api/jobs/103/activity/undo", method="POST", codes=["200"]),
        api_get("GET /api/statistics?days=14", "/api/statistics?days=14"),
        api_get("GET /api/statistics/dashboard?days=7", "/api/statistics/dashboard?days=7"),
        api_get("GET /api/jobs/export", "/api/jobs/export"),
        api_get("GET /api/auth/me", "/api/auth/me"),
        constant_timer(400),
    ]
    tg = thread_group("User journey (10 VU, 3 loops)", 10, 5, 300, children, loops=3, scheduler=False)
    return test_plan("JobFlow - User Journey", [tg])


def main() -> None:
    write("01_smoke.jmx", build_smoke())
    write("02_load.jmx", build_load())
    write("03_stress.jmx", build_stress())
    write("04_spike.jmx", build_spike())
    write("05_mass_auth.jmx", build_mass_auth())
    write("06_heavy_search.jmx", build_heavy_search())
    write("07_journey.jmx", build_journey())


if __name__ == "__main__":
    main()
