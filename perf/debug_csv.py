from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_plans as mp

DEBUG_ARGS = (
    "-Jjmeter.save.saveservice.output_format=xml "
    "-Jjmeter.save.saveservice.requestHeaders=true "
    "-Jjmeter.save.saveservice.response_data=true"
)

TOKEN = Path("perf/data/admin_token.txt").read_text(encoding="utf-8").strip()

GROOVY = (
    'log.info("DBG token_len=" + (vars.get("access_token") == null ? "null" : vars.get("access_token").length()));'
    'log.info("DBG token_head=" + (vars.get("access_token") == null ? "null" : vars.get("access_token").substring(0, 10)));'
    'log.info("DBG vars=" + vars.get("access_token") + "|" + vars.get("refresh_token"));'
)


def jsr223():
    return (
        '<JSR223Sampler guiclass="TestBeanGUI" testclass="JSR223Sampler" testname="Log vars">'
        '<stringProp name="cacheKey">true</stringProp>'
        '<stringProp name="filename"></stringProp>'
        '<stringProp name="parameters"></stringProp>'
        '<stringProp name="script">' + GROOVY + '</stringProp>'
        '<stringProp name="scriptLanguage">groovy</stringProp>'
        "</JSR223Sampler>"
    )


def build_debug() -> str:
    tg = mp.thread_group(
        "Debug",
        1,
        1,
        10,
        [
            mp.admin_csv(),
            jsr223(),
            mp.api_get("me_variable", "/api/auth/me"),
            mp.http_sampler("me_literal", "/api/auth/me", codes=["200"], use_bearer=False,
                            extra_headers=[("Authorization", "Bearer " + TOKEN)]),
            mp.http_sampler("me_literal_no_xff", "/api/auth/me", codes=["200"], use_bearer=False,
                            use_xff=False, extra_headers=[("Authorization", "Bearer " + TOKEN)]),
        ],
        loops=1,
        scheduler=False,
    )
    return mp.test_plan("JobFlow - CSV Debug", [tg])


Path("perf/results/debug").mkdir(parents=True, exist_ok=True)
Path("perf/results/debug/debug.jmx").write_text(build_debug(), encoding="utf-8")
print("wrote debug.jmx")
