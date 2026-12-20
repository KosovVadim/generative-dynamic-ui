import pytest

from ai_engine import workspace
from ai_engine.agent_loop import run_agent_loop
from ai_engine.catalog import get_catalog
from ai_engine.schemas import AgentRequest
from backend.canvas import apply_messages

EXAMPLES = {
    "matrix": dict(columns=[dict(label=k, kind=k) for k in ("resource", "start", "end", "boolean")],
                   rows=[["A", "18:00", "19:00", "false"], ["B", "18:30", "20:00", "true"]], guide="Edit"),
    "curate": dict(title="Выставки", unit="Зал", currency="₽", views=[dict(mode="split", surface="paper", gap="small", blocks=["map", "gallery"]),
                  dict(mode="stack", surface="plain", gap="normal", blocks=["covers", "editor"])],
                   sections=[dict(label=name, reason="Коллекция", article=None, location=dict(lat=48., lon=16., article=name),
                                  options=[dict(title="Зал", description="Скульптура", category="Классика",
                                                selected=True, price=None, article=None)]) for name in ("Vienna", "Linz")],
                   guide="Выберите зал")
}


EXAMPLES["calculation"] = dict(unit="кг", limit=100, lines=[
    dict(label="Пакеты", quantity=5, unit="шт", value=2)], guide="Измени количество")
EXAMPLES["spatial"] = dict(EXAMPLES["curate"], area=None)


@pytest.mark.parametrize("domain", EXAMPLES)
async def test_compact_loop(domain):
    class Client:
        supports_schema = True
        supports_preview = True

        async def complete_json(self, role, **kwargs):
            if role == "analyst":
                assert "curate" in kwargs["system_prompt"]
                return dict(domain="budget" if domain == "calculation" else "custom", interaction=domain, intent="test"), {}
            assert kwargs["response_schema"]["title"] == workspace.TYPES[domain].__name__
            return EXAMPLES[domain], {}

    req = AgentRequest(session_id="test", query="Подготовь инструмент")
    events = [e async for e in run_agent_loop(req, llm_client=Client())]
    specs = [e.payload for e in events if e.type == "a2ui_spec"]
    assert specs, events
    canvas = apply_messages({}, specs[0]["messages"])
    state = canvas["state"]
    if domain == "calculation":
        assert state["fixed"]["columns"][3]["limit"] == 100
        assert state["user"]["records"][0]["c1"] == 5
    elif domain == "matrix":
        assert state["user"]["records"][0]["c3"] is False
        assert state["fixed"]["columns"][0]["intervalRole"] == "resource"
    else:
        assert state["fixed"]["markers"][0]["id"] == state["user"]["selection"]
    data = dict(EXAMPLES[domain])
    key = {"matrix": "rows", "calculation": "lines"}.get(domain, "sections")
    data[key] = [data[key][0], {}]
    frame = workspace.preview(workspace.TYPES[domain], data, get_catalog().catalog_id)
    apply_messages({}, [frame])


def test_disable_compact(monkeypatch):
    monkeypatch.setenv("FORMA_COMPACT_PLANS", "0")
    assert not workspace.enabled()

def test_locations_required():
    with pytest.raises(ValueError):
        workspace.Spatial.model_validate(dict(EXAMPLES["spatial"], sections=[
            dict(EXAMPLES["curate"]["sections"][0], location=None)]))


def test_layout_preserves_order_and_omits_unrequested_editor():
    from backend.team_canvas import apply_team

    raw = dict(EXAMPLES["curate"])
    raw["views"] = raw["views"][:1]
    canvas = apply_team({}, workspace.Curation.model_validate(raw).compile(get_catalog().catalog_id)["messages"])
    nodes = canvas["components"]
    assert nodes["root"]["children"] == ["band0", "covers"]
    assert nodes["band0"]["children"] == ["map", "details"]
    assert nodes["band0"]["mode"] == "split"
    assert "editor" not in nodes


def test_subject_without_coordinates():
    from backend.team_canvas import apply_team

    raw = dict(EXAMPLES["curate"])
    raw["sections"] = [dict(raw["sections"][0], location=None, label="Фотоаппарат", article="Nikon D850")]
    canvas = apply_team({}, workspace.Curation.model_validate(raw).compile(get_catalog().catalog_id)["messages"])
    nodes = canvas["components"]
    assert "map" not in nodes
    assert nodes["tile0"]["asset"] == "wiki|subject||Nikon D850"


async def test_explicit_demo_uses_flights_without_rag(monkeypatch):
    from ai_engine import agent_loop
    from ai_engine.schemas import AnalysisResult

    async def analyst(**kwargs):
        return AnalysisResult(
            domain="travel", intent="Демо рейсов", needs_flights_tool=True, rag_queries=["test"],
            flight_params={"origin": "Москва", "destination": "Стамбул"},
        )

    async def flights(*args, **kwargs):
        return {"offers": []}

    async def docs(*args):
        raise AssertionError("The flight fixture does not need document retrieval")

    monkeypatch.setattr(agent_loop, "run_analyst", analyst)
    monkeypatch.setattr(agent_loop, "run_flight_search", flights)
    request = AgentRequest(session_id="test", query="Покажи рейсы из учебного каталога на 2027-05-10")
    stream = run_agent_loop(request, llm_client=object(), search_docs=docs)
    try:
        async for event in stream:
            assert event.type not in {"sources", "error"}
            if event.type == "tool_result":
                assert event.payload["tool"] == "search_flights"
                break
        else:
            raise AssertionError("Expected the requested demo tool")
    finally:
        await stream.aclose()


def test_stale_flight_tool_decision_becomes_web_search():
    from ai_engine.clarification import continue_analysis
    from ai_engine.schemas import AnalysisResult

    request = AgentRequest(session_id="test", query="Найди рейсы Казань — Тбилиси")
    result = continue_analysis(request, AnalysisResult(
        domain="travel", intent="Подбор рейсов", needs_flights_tool=True,
        flight_params={"origin": "Казань", "destination": "Тбилиси"},
    ))
    assert not result.needs_flights_tool
    assert result.web_query == "авиарейсы Казань Тбилиси"
    assert result.generate_canvas


def test_area_filter_rebuilds_all_links():
    from backend.team_canvas import apply_team

    raw = dict(EXAMPLES["spatial"], area=dict(lat=48., lon=16., radius_km=15))
    raw["sections"] = [dict(raw["sections"][0], location=dict(lat=49., lon=16., article="Distant")),
                       raw["sections"][1]]
    canvas = apply_team({}, workspace.Spatial.model_validate(raw).compile(get_catalog().catalog_id)["messages"])
    fixed = canvas["state"]["fixed"]
    assert len(fixed["markers"]) == len(fixed["items"]) == 1
    assert fixed["markers"][0]["id"] == fixed["items"][0]["group"] == "g0"
    assert fixed["markers"][0]["label"] == "Linz"


def test_generation_modes_share_design_brief_without_a2ui_wire_rules():
    from ai_engine.itinerary import INSTRUCTIONS
    from ai_engine.prompts.ui_generator import PRODUCT_BRIEF, build_ui_system_prompt

    assert build_ui_system_prompt("custom").count(PRODUCT_BRIEF) == 1
    for prompt in [INSTRUCTIONS, *(workspace.instructions(m) for m in workspace.TYPES.values())]:
        assert prompt.count(PRODUCT_BRIEF) == 1
        assert "dataModel.fixed.guide" not in prompt


@pytest.mark.parametrize("mode", ["calculation", "matrix"])
def test_select_by_required_effects_not_subject(mode, monkeypatch):
    from ai_engine.program import Program
    from ai_engine.schemas import AnalysisResult

    monkeypatch.setenv("FORMA_COMPACT_PLANS", "1")
    request = AgentRequest(session_id="test", query="Размер партии")
    analysis = AnalysisResult(domain="custom", interaction=mode, intent="estimate")
    assert workspace.select(request, analysis, get_catalog()) is workspace.TYPES[mode]
    analysis.parameters["outputs"] = ["total", "remaining"]
    assert workspace.select(request, analysis, get_catalog()) is workspace.TYPES[mode]
    analysis.parameters["outputs"].append("share")
    assert workspace.select(request, analysis, get_catalog()) is Program
    analysis.parameters.clear()
    analysis.parameters["custom_logic"] = True
    assert workspace.select(request, analysis, get_catalog()) is Program


async def test_program_repair_receives_draft_and_line_without_echoing_user_data():
    class Client:
        supports_schema = True
        calls = 0

        async def complete_json(self, role, **kwargs):
            self.calls += 1
            if role == "analyst":
                return dict(domain="custom", interaction="program", intent="practice"), {}
            if self.calls == 2:
                return {"source": "const x=1;\nreturn broken_private_marker(;"}, {}
            prompt = kwargs["user_prompt"]
            assert 'source="rejected_source"' in prompt
            assert "broken_private_marker" in prompt
            assert "near line 2" in prompt
            return {"source": "return '<p>OK</p>';"}, {}

    client = Client()
    request = AgentRequest(session_id="test", query="Practice")
    events = [e async for e in run_agent_loop(request, llm_client=client)]
    assert client.calls == 3
    assert any(e.type == "a2ui_spec" for e in events)
    assert "broken_private_marker" not in str(events)


def test_program_streams_only_data_and_seeds_the_same_state():
    import json
    from ai_engine.program import Program
    from ai_engine.streaming import PreviewStream
    from backend.team_canvas import apply_team

    frames = []
    catalog = get_catalog().catalog_id
    stream = PreviewStream(frames.append, lambda data: workspace.preview(Program, data, catalog))
    raw = '{"opening":["A", "B"], "source":"if (action) {'
    first = '{"opening":["A",'
    stream.feed(first, first)
    assert len(frames) == 1
    stream.feed(raw, raw[len(first):])
    assert len(frames) == 2
    from backend.team_canvas import validator
    for frame in frames:
        assert validator().validate({"messages": [frame]}, []).valid
    canvas = apply_team(None, frames[-1:])
    assert canvas["components"]["item1"]["text"] == "B"
    assert "source" not in str(frames)
    result = Program(opening=["A", "B"], source="return s.opening.join()").compile(catalog)
    assert json.loads(apply_team(None, result["messages"])["state"]["user"]["app"])["opening"] == ["A", "B"]
    assert workspace.preview(Program, {"source": "return 42"}, catalog) is None


def test_program_preview_stops_before_guest_code_even_with_brackets_in_text():
    from ai_engine.streaming import PreviewStream

    frames = []
    stream = PreviewStream(frames.append, lambda data: data.get("opening"), opening_only=True)
    partial = '{"opening":["A ]'
    stream.feed(partial, partial)
    assert not stream.finished
    delta = ' B","C"]'
    stream.feed(partial + delta, delta)
    assert frames[-1] == ["A ] B", "C"]
    assert not stream.needs_snapshot(',"source":"return [')
    assert stream.finished


def test_program_stream_reveals_partial_text_but_never_source():
    from ai_engine.streaming import PreviewStream

    frames = []
    stream = PreviewStream(frames.append, lambda data: data["opening"], opening_only=True)
    first = '{"opening":["Начало длинного вопроса'
    stream.feed(first, first)
    assert frames == [["Начало длинного вопроса"]]
    rest = ' с символом ] внутри"],"source":"secret"}'
    stream.feed(first + rest, rest)
    assert frames[-1] == ["Начало длинного вопроса с символом ] внутри"]
    assert stream.finished
