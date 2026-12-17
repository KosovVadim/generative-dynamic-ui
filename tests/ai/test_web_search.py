import base64
import json
from urllib.parse import parse_qs

import httpx
import pytest

from ai_engine.config import AISettings
from tools import web_search


def xml_response(response: str) -> httpx.Response:
    data = f'<?xml version="1.0"?><yandexsearch><response>{response}</response></yandexsearch>'
    return httpx.Response(200, json={"rawData": base64.b64encode(data.encode()).decode()})


def settings() -> AISettings:
    return AISettings(_env_file=None, yandex_search_api_key="test-key", yandex_search_folder_id="test-folder")


@pytest.mark.asyncio
async def test_yandex_search_reads_public_pages_and_keeps_partial_results(monkeypatch):
    seen = []

    def handle(request):
        seen.append((request.method, str(request.url)))
        if str(request.url) == web_search.YANDEX_URL:
            assert request.headers["authorization"] == "Api-Key test-key"
            assert b'"folderId":"test-folder"' in request.content
            assert b'"searchType":"SEARCH_TYPE_RU"' in request.content
            return xml_response(
                "<results><grouping><group>"
                "<doc><url>https://venue.example/old</url></doc>"
                "<doc><url>https://closed.example/venue</url></doc>"
                "</group></grouping></results>"
            )
        assert "authorization" not in request.headers
        if request.url.path == "/old":
            return httpx.Response(302, headers={"location": "/hall?guests=30"})
        if request.url.host == "closed.example":
            return httpx.Response(403)
        return httpx.Response(200, text=(
            "<html><head><title>Зал Атриум</title></head><body>"
            "<script>ignored</script><p>Банкетный зал в Томске.</p><p>До 40 гостей.</p>"
            "</body></html>"
        ), headers={"content-type": "text/html; charset=utf-8"})

    original = httpx.AsyncClient
    monkeypatch.setattr(web_search.httpx, "AsyncClient", lambda **_: original(transport=httpx.MockTransport(handle)))
    result = await web_search.search_web("банкетный зал Томск 30 гостей", settings())
    page, = result.pages
    assert result.status == "partial"
    assert page.title == "Зал Атриум"
    assert page.url == "https://venue.example/hall?guests=30"
    assert "До 40 гостей." in page.excerpt and "ignored" not in page.excerpt
    assert len(seen) == 4


@pytest.mark.asyncio
@pytest.mark.parametrize(("response", "status"), [
    ('<error code="15">Нет результатов</error>', "empty"),
    ('<error code="42">Нет доступа</error>', "unavailable"),
    ("<results><group><doc><url>https://closed.example/venue</url></doc></group></results>", "unreadable"),
])
async def test_yandex_search_reports_distinct_failures(monkeypatch, response, status):
    original = httpx.AsyncClient

    def handle(request):
        return xml_response(response) if str(request.url) == web_search.YANDEX_URL else httpx.Response(403)

    monkeypatch.setattr(web_search.httpx, "AsyncClient", lambda **_: original(transport=httpx.MockTransport(handle)))
    result = await web_search.search_web("Томск", settings())
    assert result.status == status
    expected_links = ("https://closed.example/venue",) if status == "unreadable" else ()
    assert result.unverified_links == expected_links


@pytest.mark.asyncio
async def test_page_reader_rejects_nonpublic_destination():
    async with httpx.AsyncClient(transport=web_search.PublicPageTransport(), trust_env=False) as reader:
        assert await web_search.read_candidate(reader, "http://127.0.0.1/", "площадка") is None


@pytest.mark.asyncio
@pytest.mark.parametrize(("api_status", "hits", "expected"), [
    (200, [{"url": "https://venue.example/hall"}], "ok"),
    (200, [], "empty"),
    (429, [], "unavailable"),
])
async def test_tavily_uses_basic_search_and_reads_source(monkeypatch, api_status, hits, expected):
    seen = []

    def handle(request):
        seen.append(str(request.url))
        if str(request.url) == web_search.TAVILY_URL:
            assert request.headers["authorization"] == "Bearer tvly-test"
            body = json.loads(request.content)
            assert body["query"] == "банкетный зал Томск"
            assert body["search_depth"] == "basic" and not body["auto_parameters"]
            return httpx.Response(api_status, json={"results": hits})
        assert str(request.url) == "https://venue.example/hall"
        assert "authorization" not in request.headers
        return httpx.Response(200, text="Банкетный зал. До 40 гостей.",
                              headers={"content-type": "text/plain; charset=utf-8"})

    original = httpx.AsyncClient
    monkeypatch.setattr(web_search.httpx, "AsyncClient", lambda **_: original(transport=httpx.MockTransport(handle)))
    cfg = settings().model_copy(update={"web_search_provider": "tavily", "tavily_api_key": "tvly-test"})
    result = await web_search.search_web("банкетный зал Томск", cfg)
    assert result.status == expected
    assert seen == [web_search.TAVILY_URL] + (["https://venue.example/hall"] if hits else [])
    if hits:
        assert "До 40 гостей." in result.pages[0].excerpt


@pytest.mark.asyncio
@pytest.mark.parametrize(("results", "errors", "expected"), [
    ([{"url": "https://venue.example/hall"}], [], "ok"),
    ([{"url": "https://venue.example/hall"}], [["yandex", "timeout"]], "partial"),
    ([], [], "empty"),
    ([], [["yandex", "too many requests"]], "unavailable"),
])
async def test_searxng_search_posts_form_and_keeps_source_verification(monkeypatch, results, errors, expected):
    seen = []

    def handle(request):
        seen.append((request.method, str(request.url)))
        assert "authorization" not in request.headers
        if request.url.host == "searxng":
            assert request.headers["content-type"] == "application/x-www-form-urlencoded"
            assert parse_qs(request.content.decode()) == {
                "q": ["банкетный зал Томск"], "format": ["json"], "language": ["ru-RU"], "categories": ["general"],
            }
            return httpx.Response(200, json={"results": results, "unresponsive_engines": errors})
        assert str(request.url) == "https://venue.example/hall"
        return httpx.Response(200, text="Банкетный зал. До 40 гостей.",
                              headers={"content-type": "text/plain; charset=utf-8"})

    original = httpx.AsyncClient
    monkeypatch.setattr(web_search.httpx, "AsyncClient", lambda **_: original(transport=httpx.MockTransport(handle)))
    cfg = settings().model_copy(update={"web_search_provider": "searxng", "searxng_base_url": "http://searxng:8080/"})
    result = await web_search.search_web("банкетный зал Томск", cfg)
    assert result.status == expected
    assert seen == [("POST", "http://searxng:8080/search")] + (
        [("GET", "https://venue.example/hall")] if results else []
    )
    if results:
        assert "До 40 гостей." in result.pages[0].excerpt


@pytest.mark.asyncio
async def test_searxng_requires_a_base_url_even_with_yandex_credentials():
    cfg = settings().model_copy(update={"web_search_provider": "searxng"})
    assert await web_search.search_web("Томск", cfg) == web_search.WebSearch("unconfigured")


def test_searxng_discards_yandex_generated_answer_placeholder():
    body = json.dumps({"results": [
        {"url": "http://yandex.ru/genanswer_fake_BSA"},
        {"url": "https://venue.example/hall"},
    ]}).encode()
    assert web_search.searxng_results(body) == (["https://venue.example/hall"], False)


def test_unverified_links_exclude_non_web_and_internal_addresses():
    assert web_search.unverified_result_links([
        "https://venue.example/hall#details",
        "https://venue.example/hall",
        "http://127.0.0.1/",
        "http://service.local/",
        "javascript:alert(1)",
    ]) == ("https://venue.example/hall",)



@pytest.mark.asyncio
async def test_page_dns_rejects_nonpublic_answers_and_keeps_tls_identity(monkeypatch):
    address = "127.0.0.1"
    requests = []

    def resolve(request):
        assert request.url.host == "8.8.8.8"
        assert request.headers["Host"] == "dns.google"
        assert request.extensions["sni_hostname"] == "dns.google"
        assert request.url.params["name"] == "example.org"
        records = [{"type": 1, "data": address}] if request.url.params["type"] == "1" else []
        return httpx.Response(200, json={"Status": 0, "Answer": records})

    async def dial(transport, request):
        requests.append(request)
        return httpx.Response(200, content=b"Public page", headers={"Content-Type": "text/plain"})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", dial)
    async with httpx.AsyncClient(transport=httpx.MockTransport(resolve)) as resolver:
        async with httpx.AsyncClient(transport=web_search.PublicPageTransport(resolver=resolver)) as reader:
            assert await web_search.read_candidate(reader, "https://example.org/", "public") is None
            assert not requests
            address = "93.184.216.34"
            page = await web_search.read_candidate(reader, "https://example.org/", "public")
            assert page and page.excerpt == "Public page"
    request, = requests
    assert request.url.host == address
    assert request.headers["Host"] == "example.org"
    assert request.extensions["sni_hostname"] == "example.org"


def test_short_replies_advance_even_when_analyst_repeats_question():
    from ai_engine.clarification import clarification_for, continue_analysis
    from ai_engine.schemas import AgentRequest, AnalysisResult, ClarificationState

    state = ClarificationState(
        goal="Спланируй отдых в Томске", intent="отдых", parameters={"period": "20-30 декабря"},
        constraints=[], missing_fields=["interests", "budget"], web_query="Томск зимой", generate_canvas=True,
    )
    request = AgentRequest(session_id="test", query="Активные", clarification_state=state)
    stale = AnalysisResult(domain="travel", intent="отдых", missing_fields=["interests", "budget"],
                           clarification={"plan": "Уточню детали.", "question": "Что вам интересно?"})
    analysis = continue_analysis(request, stale)
    question, state = clarification_for(request, analysis)
    assert state.missing_fields == ["budget"]
    assert "бюджет" in question.question
    request = AgentRequest(session_id="test", query="Неограниченный", clarification_state=state)
    result = continue_analysis(request, stale)
    assert not result.missing_fields and result.web_query == "Томск зимой"
    assert result.parameters == {"period": "20-30 декабря", "interests": ["активные"], "budget": "без ограничений"}


def test_passage_reference_is_scoped_to_its_source():
    from ai_engine.web_research import WebFinding, checked_finding

    page = web_search.WebPage("rink", "Каток", "https://example.org", "Каток открыт.\nВход свободный.")
    row = WebFinding(source_id="rink", title=None, quote="p1", price="p2", capacity=None, availability=None)
    finding = checked_finding(row, page)
    assert finding.quote == "Каток открыт." and finding.price == "Вход свободный."
    assert checked_finding(row.model_copy(update={"quote": "p3"}), page) is None


def test_active_winter_search_uses_destination_with_unlimited_budget():
    from ai_engine.schemas import AnalysisResult
    from ai_engine.web_research import plan_search_queries

    analysis = AnalysisResult(domain="travel", intent="отдых", parameters={
        "destination": "Томск", "interests": ["активные"], "period": "20–30 декабря", "budget": "без ограничений",
    })
    _, alternate = plan_search_queries("Томск афиша", analysis)
    assert alternate == "Томск цены катки лыжные трассы декабря расписание"


def test_freeform_clarification_answers_never_repeat_question():
    from ai_engine.clarification import clarification_for, continue_analysis
    from ai_engine.schemas import AgentRequest, AnalysisResult, ClarificationState
    from shared.clarification import Clarification

    prev_q = Clarification(plan="Уточню детали.", question="Какие занятия или форматы отдыха вам интересны?")
    state = ClarificationState(
        goal="Привет, помоги спланировать отдых в Томске с 20 по 30 декабря",
        intent="отдых",
        parameters={"period": "20–30 декабря", "location": "Томск"},
        constraints=[],
        missing_fields=["activity_type", "rough_budget"],
        web_query="",
        generate_canvas=True,
    )
    # Free-form interests answer when Analyst forgets to record parameters and repeats the question.
    req1 = AgentRequest(session_id="t", query="Катки и лыжи", previous_clarification=prev_q, clarification_state=state)
    stale = AnalysisResult(
        domain="travel",
        intent="отдых",
        continues_task=False,
        missing_fields=["activity_type", "rough_budget"],
        clarification={"plan": "Уточню детали.", "question": "Какие виды отдыха вам интересны?"},
    )
    res1 = continue_analysis(req1, stale)
    q2, state2 = clarification_for(req1, res1)
    assert state2.missing_fields == ["budget"]
    assert state2.parameters["interests"] == ["Катки и лыжи"]
    assert "бюджет" in q2.question.casefold()

    # Meta-question should NOT falsely fill budget.
    meta_req = AgentRequest(session_id="t", query="А что это значит?", previous_clarification=q2, clarification_state=state2)
    meta_res = continue_analysis(meta_req, AnalysisResult(domain="travel", intent="отдых", continues_task=True, missing_fields=["budget"]))
    assert meta_res.missing_fields == ["budget"]

    # Numeric/free-form budget answer advances to completion.
    req2 = AgentRequest(session_id="t", query="до 5000 руб", previous_clarification=q2, clarification_state=state2)
    res2 = continue_analysis(req2, stale)
    assert res2.missing_fields == []
    assert res2.parameters["budget"] == "до 5000 руб"


def test_plan_search_queries_injects_missing_city_and_interests():
    from ai_engine.schemas import AnalysisResult
    from ai_engine.web_research import plan_search_queries

    analysis = AnalysisResult(domain="travel", intent="отдых", parameters={
        "location": "Томск", "interests": ["активные", "лыжи"], "period": "20–30 декабря", "budget": "без ограничений",
    })
    primary, alternate = plan_search_queries("зимний отдых декабрь", analysis, "Спланируй отдых в Томске")
    assert primary.startswith("Томск ")
    assert "активные" in primary.casefold()
    assert alternate.startswith("Томск ")


@pytest.mark.asyncio
async def test_verify_findings_filters_moscow_and_accepts_relaxed_json_and_long_lines():
    from ai_engine.schemas import AnalysisResult
    from ai_engine.token_budget import TokenBudgetManager
    from ai_engine.web_research import verify_findings

    moscow_page = web_search.WebPage(
        "msk1", "Афиша Москвы: главные катки зимы", "https://www.afisha.ru/msk/events/",
        "Каток на ВДНХ работает ежедневно, вход от 600 рублей.",
    )
    long_schedule = (
        "Лыжная база «Метелица» в Томске (Академгородок): прокат беговых лыж открыт ежедневно с 09:00 до 21:00, "
        + ", ".join(f"трасса №{i} освещена вечером и подготовлена ратраком для конькового хода" for i in range(1, 9))
    )
    assert len(long_schedule) > 450
    tomsk_page = web_search.WebPage(
        "tsk1", "Лыжная база Метелица — Томск", "https://metelitsa.tomsk.ru/schedule", long_schedule,
    )
    search = web_search.WebSearch("ok", (moscow_page, tomsk_page))
    analysis = AnalysisResult(
        domain="travel", intent="Спланировать активный отдых",
        parameters={"destination": "Томск", "budget": "без ограничений"}, generate_canvas=True,
    )
    captured_prompts: list[str] = []

    class RelaxedModel:
        supports_schema = False

        async def complete_json(self, *, role, system_prompt, user_prompt, **kwargs):
            captured_prompts.append(user_prompt)
            # Omitted nullable keys, extra key, uppercase S1:P1 alias, >5 items
            item = {"source_id": "S1:P1", "title": "Лыжная база Метелица", "quote": "S1:P1", "extra_note": "ok"}
            return {"findings": [item] * 6}, {"input_tokens": 100, "output_tokens": 40, "reasoning_tokens": 0}

    report = await verify_findings(
        search, analysis, RelaxedModel(), TokenBudgetManager(),
        goal="Привет, помоги спланировать отдых в Томске с 20 по 30 декабря",
    )
    assert "afisha.ru/msk" not in captured_prompts[0]
    assert report.status == "ok"
    assert report.venues is False
    assert len(report.findings) == 1
    assert report.findings[0].source_id == "tsk1"
    assert "Метелица" in report.findings[0].quote


@pytest.mark.asyncio
async def test_live_deepseek_quirks_russian_plan_past_year_and_unlimited_budget_prompt():
    from ai_engine.clarification import clarification_for, continue_analysis
    from ai_engine.schemas import AgentRequest, AnalysisResult
    from ai_engine.token_budget import TokenBudgetManager
    from ai_engine.web_research import generate_web_plan

    req = AgentRequest(session_id="t", query="Привет, помоги спланировать отдых в Томске с 20 по 30 декабря")
    raw_analysis = AnalysisResult(
        domain="travel",
        intent="plan trip",
        parameters={"destination": "Томск", "date_start": "2025-12-20"},
        constraints=["dates: 2023-12-20 to 2023-12-30"],
        missing_fields=["interests", "budget"],
        web_query="Томск активный отдых 20–30 декабря 2025 катки",
        generate_canvas=True,
        clarification={"plan": "Sort out the leisure-trip requirements.", "question": "Какие занятия вам интересны?"},
    )
    cleaned = continue_analysis(req, raw_analysis)
    assert "2025" not in cleaned.web_query
    assert "2025" not in str(cleaned.parameters)
    assert "2023" not in str(cleaned.constraints)
    clar, _ = clarification_for(req, cleaned)
    assert "Sort out" not in clar.plan and "Уточню" in clar.plan

    seen_sys: list[str] = []

    class PlanModel:
        supports_schema = False

        async def complete_json(self, *, role, system_prompt, user_prompt, **kwargs):
            seen_sys.append(system_prompt)
            return {"title": "Активный отдых в Томске", "steps": ["Каток — 300 ₽/час"]}, {"input_tokens": 50, "output_tokens": 30}

    unlimited_analysis = cleaned.model_copy(update={"missing_fields": [], "parameters": {"city": "Томск", "budget": "без ограничений"}})
    await generate_web_plan(req, unlimited_analysis, {"status": "ok", "verified_findings": []}, "demo", PlanModel(), TokenBudgetManager())
    assert "never claim the budget is zero" in seen_sys[0]


def test_interactive_plan_and_flight_canvases_pass_full_a2ui_validation():
    from ai_engine.a2ui_validator import A2UIValidator
    from ai_engine.catalog import get_catalog
    from ai_engine.clarification import continue_analysis
    from ai_engine.schemas import AgentRequest, AnalysisResult
    from ai_engine.web_research import flight_planner_canvas, plan_canvas
    from backend.team_canvas import apply_team

    catalog = get_catalog()
    validator = A2UIValidator(catalog)

    # 1. Interactive leisure plan with sliders, chips, switches, checkboxes, buttons, tabs, chart
    spec = plan_canvas(
        "Активный отдых в Томске",
        ["21 декабря: Каток на Красноармейской", "22 декабря: Лыжная база Сосновый бор"],
        catalog.catalog_id,
        options=[
            {"id": "o1", "title": "Каток на Красноармейской", "category": "Катки",
             "details": "Прокат коньков 300 ₽/час", "price": 300, "price_label": "300 ₽/час",
             "verified": True, "selected": True, "url": "https://www.riatomsk.ru/article/20261211/katki"},
            {"id": "o2", "title": "Лыжная база Сосновый бор", "category": "Лыжи",
             "details": "Трасса 5 км, прокат 225 ₽", "price": 225, "price_label": "225 ₽",
             "verified": True, "selected": True, "url": "https://www.riatomsk.ru/article/20261212/ski"},
        ],
        categories=["Катки", "Лыжи"],
    )
    res = validator.validate(spec, grounded_sources=[])
    assert res.valid, res.errors
    applied = apply_team({}, res.sanitized_spec["messages"])
    kinds = {node["component"] for node in applied["components"].values()}
    assert {"Slider", "NumberInput", "ChoicePicker", "Switch", "CheckBox", "Button", "Tabs", "Metric", "ProgressBar", "BarChart"} <= kinds

    # 2. Interactive flight planner passes full A2UI validation & team_canvas bindings
    flight_spec = flight_planner_canvas(
        "Перелёт: Томск — Мальдивы",
        origin="Томск",
        destination="Мальдивы",
        depart_date="2026-03-01",
        passengers=1,
        catalog_id=catalog.catalog_id,
        links=["https://www.aviasales.ru/countries/maldivy"],
    )
    fres = validator.validate(flight_spec, grounded_sources=[])
    assert fres.valid, fres.errors
    fapplied = apply_team({}, fres.sanitized_spec["messages"])
    fkinds = {node["component"] for node in fapplied["components"].values()}
    assert {"DateTimeInput", "Slider", "NumberInput", "ChoicePicker", "Switch", "Button", "Tabs", "Metric"} <= fkinds

    # 3. Unnecessary 'year' clarification is dropped when month/dates are already in the prompt
    req = AgentRequest(session_id="y", query="Спланируй активный отдых в Томске на 20-30 декабря")
    a = AnalysisResult(
        domain="travel", intent="отдых", parameters={"destination": "Томск", "period": "20-30 декабря"},
        missing_fields=["year"], clarification={"plan": "Уточню год.", "question": "На какой год?"},
        web_query="Томск активный отдых 20-30 декабря", generate_canvas=True,
    )
    cleaned = continue_analysis(req, a)
    assert cleaned.missing_fields == [] and cleaned.clarification is None


def test_choice_question_and_delegation_continue_pending_task():
    from ai_engine.clarification import clarification_for, continue_analysis
    from ai_engine.schemas import AgentRequest, AnalysisResult
    from shared.clarification import Clarification

    request = AgentRequest(session_id="test", query="Помоги составить программу")
    question = Clarification(plan="Составлю программу.", question="Какие темы включить?",
                             options=["Дизайн", "дизайн", "Музыка", "Свой вариант", "Кино", "Театр"], multiple=True)
    analysis = AnalysisResult(domain="custom", intent="Программа", missing_fields=["topics"],
                              clarification=question)
    asked, state = clarification_for(request, analysis)
    assert asked.options == ["Дизайн", "Музыка", "Кино"] and asked.multiple
    reply = AgentRequest(session_id="test", query="Реши за меня", previous_clarification=asked,
                         clarification_state=state)
    resumed = continue_analysis(reply, analysis)
    assert resumed.continues_task and not resumed.missing_fields
    assert "topics" in resumed.deferred_fields
