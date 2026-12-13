"""Check actual prompt assembly without making provider calls."""

from unittest.mock import AsyncMock

import pytest

from ai_engine.catalog import get_catalog
from ai_engine.context_builder import build_ui_generator_user_message
from ai_engine.llm_client import MockLLMClient
from ai_engine.schemas import AgentRequest, AnalysisResult, SourceRef
from ai_engine.token_budget import BudgetExceededError, TokenBudgetManager
from ai_engine.ui_generator import run_ui_generator
from backend.canvas import apply_messages


def test_prompt_hints_match_visible_components():
    catalog = get_catalog()
    prompt = catalog.to_compact_prompt_spec({"List", "Table", "Button"})
    assert "format=text|number|boolean|date" in prompt
    assert "numeric fields only" in prompt
    assert "Timer:" not in prompt and "Kanban:" not in prompt
    assert "Kanban:" in catalog.to_compact_prompt_spec()


async def test_event_draft_creates_bound_program_and_estimate():
    client = AsyncMock()
    draft = {
        "title": "День рождения",
        "summary": "Выберите формат и уточните смету.",
        "assumptions": "Расчёт на 8 гостей. Суммы ориентировочные.",
        "currency": "RUB",
        "labels": {
            "format": "Формат", "program": "Программа", "estimate": "Смета", "item": "Статья",
            "amount": "Сумма", "total": "Итого", "newCost": "Новая статья",
        },
        "formats": [
            {"label": "Дома", "program": ["Ужин", "Настольные игры"]},
            {"label": "В кафе", "program": ["Ужин в кафе", "Прогулка"]},
        ],
        "costs": [{"label": "Еда", "amount": 5000}],
    }
    client.complete_json.return_value = (draft, {})
    response = await run_ui_generator(
        request=AgentRequest(session_id="test", query="Спланируй день рождения"),
        analysis=AnalysisResult(domain="event_planning", intent="Спланировать праздник"),
        catalog=get_catalog(), sources=[], tool_results={}, llm_client=client, budget=TokenBudgetManager(),
    )
    saved = apply_messages({}, response["messages"])
    nodes = saved["components"]
    assert nodes["format"]["value"] == nodes["program"]["rows"]["args"]["value"] == {"@path": "/user/format"}
    assert nodes["estimate"]["rows"] == nodes["total"]["value"]["args"]["value"]["args"]["items"]
    assert nodes["estimate"]["addAction"]["functionCall"]["args"]["target"] == "/user/costs"
    assert saved["state"]["user"]["costs"][0]["amount"] == 5000


async def test_venue_request_with_custom_analysis_creates_place_comparison():
    response = await run_ui_generator(
        request=AgentRequest(
            session_id="test",
            query="Привет! Дай мне интерфейс, чтобы я мог выбрать место для празднования моего дня рождения",
        ),
        analysis=AnalysisResult(domain="custom", intent="Выбрать место", missing_fields=["город"]),
        catalog=get_catalog(), sources=[], tool_results={}, llm_client=MockLLMClient(),
        budget=TokenBudgetManager(),
    )
    saved = apply_messages({}, response["messages"])
    nodes = saved["components"]
    assert saved["surfaceId"] == "event_venue"
    assert len(nodes["comparison"]["rows"]) >= 2
    assert "estimate" not in nodes
    assert nodes["venue"]["value"] == nodes["checklist"]["rows"]["args"]["value"] == {"@path": "/user/venue"}
    assert {row["venue"] for row in saved["state"]["fixed"]["checks"]} == {
        row["id"] for row in nodes["venue"]["options"]
    }


def test_shorter_evidence_still_fits_after_oversized_chunk():
    args = dict(
        request=AgentRequest(session_id="test", query="Сравнить"),
        analysis=AnalysisResult(domain="comparison", intent="Сравнить"),
        catalog=get_catalog(),
        tool_results={},
    )
    base = build_ui_generator_user_message(**args, sources=[], max_context_tokens=6000)
    prompt = build_ui_generator_user_message(
        **args,
        sources=[
            SourceRef(source_id="long", doc_id="a", title="A", excerpt="word " * 3000),
            SourceRef(source_id="short", doc_id="b", title="B", excerpt="proof"),
        ],
        max_context_tokens=TokenBudgetManager.estimate_text_tokens(base) + 150,
    )
    assert "[short]" in prompt and "[long]" not in prompt


async def test_edit_preserves_surface_and_fails_before_call_if_too_large():
    client = AsyncMock()
    client.complete_json.return_value = ({}, {})
    request = AgentRequest(
        session_id="test", query="Смени название",
        current_ui_spec={"surfaceId": "saved-view"},
        current_data_model={"user": {"draft": "keep-me"}},
    )
    args = dict(request=request, analysis=AnalysisResult(domain="travel", intent="rename"),
                catalog=get_catalog(), sources=[], tool_results={}, llm_client=client)
    await run_ui_generator(**args, budget=TokenBudgetManager())
    sent = client.complete_json.call_args.kwargs
    assert "saved-view" in sent["user_prompt"] and "keep-me" in sent["user_prompt"]
    assert "Illustration only." not in sent["system_prompt"]
    request.current_data_model = {"user": {"draft": "long field " * TokenBudgetManager().max_input_tokens}}
    with pytest.raises(BudgetExceededError):
        await run_ui_generator(**args, budget=TokenBudgetManager())
    client.complete_json.assert_awaited_once()


async def test_retry_reserves_room_for_validation_feedback():
    client = AsyncMock()
    client.complete_json.return_value = ({}, {})
    budget = TokenBudgetManager()
    args = dict(
        request=AgentRequest(session_id="test", query="План поездки"),
        analysis=AnalysisResult(domain="travel", intent="plan"),
        catalog=get_catalog(), tool_results={}, llm_client=client,
        validation_feedback=["invalid property " * 200],
    )
    await run_ui_generator(**args, budget=budget, sources=[])
    first = client.complete_json.call_args.kwargs
    used = sum(budget.estimate_text_tokens(first[k]) for k in ("user_prompt", "system_prompt"))
    budget = TokenBudgetManager(max_input_tokens=used + 150)
    source = SourceRef(source_id="big", doc_id="a", title="A", excerpt="word " * 240)
    await run_ui_generator(**args, budget=budget, sources=[source])
    sent = client.complete_json.call_args.kwargs
    assert "invalid property" in sent["user_prompt"] and "[big]" not in sent["user_prompt"]
    assert "Illustration only." not in sent["system_prompt"]


def test_route_prompt_exposes_linked_panes():
    prompt = build_ui_generator_user_message(
        request=AgentRequest(session_id="test", query="Изменить порядок городов"),
        analysis=AnalysisResult(domain="travel", intent="reorder"),
        catalog=get_catalog(), tool_results={}, sources=[], max_context_tokens=6000,
    )
    assert "two Column children with weight" in prompt
    assert "position:{lat,lon}" in prompt
    assert "itemTemplate=child id with relative @path" in prompt


def test_system_contract_example_passes_agent_and_backend_validation():
    import json

    from ai_engine.a2ui_validator import A2UIValidator
    from ai_engine.prompts.ui_generator import A2UI_CONTRACT, build_ui_system_prompt
    from backend.canvas import apply_messages

    catalog = get_catalog()
    for domain in ("travel", "math", ""):
        assert build_ui_system_prompt(domain).startswith(A2UI_CONTRACT)
    example = next(line for line in A2UI_CONTRACT.splitlines() if line.startswith("{"))
    payload = json.loads(example.replace("<catalogId>", catalog.catalog_id))
    result = A2UIValidator(catalog).validate(payload, grounded_sources=[])
    assert result.valid, result.errors
    apply_messages({}, result.sanitized_spec["messages"])


def test_unfamiliar_task_keeps_guide_optional_and_validates_fixed_data():
    from ai_engine.a2ui_validator import A2UIValidator
    from ai_engine.prompts.ui_generator import build_ui_system_prompt
    from backend.canvas import apply_messages

    prompt = build_ui_system_prompt("rehearsal_cues")
    assert "Illustration only." not in prompt
    assert "For unfamiliar tasks" in prompt and "dataModel.fixed.guide" in prompt
    catalog = get_catalog()
    spec = {
        "surfaceId": "rehearsal", "catalogId": catalog.catalog_id,
        "components": [
            {"id": "root", "component": "Column", "children": ["cue", "line"]},
            {"id": "cue", "component": "CheckBox", "label": "Подсказка", "value": {"@path": "/user/show"}},
            {"id": "line", "component": "Conditional", "condition": {"@path": "/user/show"}, "whenTrue": "first"},
            {"id": "first", "component": "Text", "text": "Первое слово — Солнце"},
        ],
        "dataModel": {
            "user": {"show": False},
            "fixed": {"guide": {"target": "cue", "text": "Открой первое слово реплики"}},
        },
    }
    payload = {"messages": [{"version": "1.0", "createSurface": spec}]}
    result = A2UIValidator(catalog).validate(payload, grounded_sources=[])
    assert result.valid, result.errors
    canvas = apply_messages({}, result.sanitized_spec["messages"])
    assert canvas["state"]["fixed"] == spec["dataModel"]["fixed"]


@pytest.mark.asyncio
async def test_long_surface_still_fits_after_truncated_first_attempt():
    import json
    from pathlib import Path

    from ai_engine.config import AISettings
    from ai_engine.llm_client import LLMOutputParseError
    from backend.config import Settings
    from backend.domain import Budget, Problem
    from shared.generation_limits import UI_RESPONSE_TOKENS

    settings = AISettings(_env_file=None)
    assert settings.llm_call_timeout_seconds < settings.request_timeout_seconds < Settings(_env_file=None).turn_seconds
    budget = TokenBudgetManager()
    assert (settings.max_input_tokens, settings.max_output_tokens) == (budget.max_input_tokens, budget.max_output_tokens)
    server = Budget()
    budget.record_call(1000, 600)
    server.add("analyst", 1000, 600)
    fixture = Path(__file__).parents[2] / "frontend/lib/demo/collection.json"
    payload = {"messages": json.loads(fixture.read_text(encoding="utf-8"))}
    size = budget.estimate_text_tokens(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    assert 2400 < size < UI_RESPONSE_TOKENS
    usage = {"input_tokens": 7000, "output_tokens": UI_RESPONSE_TOKENS}
    client = AsyncMock()
    client.complete_json.side_effect = [
        LLMOutputParseError("finish_reason=length", usage=usage),
        (payload, usage),
    ]
    args = dict(request=AgentRequest(session_id="test", query="Спланируй путешествие"),
                analysis=AnalysisResult(domain="travel", intent="plan"), catalog=get_catalog(),
                sources=[], tool_results={}, llm_client=client, budget=budget)
    with pytest.raises(LLMOutputParseError):
        await run_ui_generator(**args)
    assert await run_ui_generator(**args, validation_feedback=["shorten"]) == payload
    for call in client.complete_json.await_args_list:
        assert call.kwargs["max_tokens"] == UI_RESPONSE_TOKENS
        server.add("ui_generator", 7000, UI_RESPONSE_TOKENS)
    assert budget.remaining_output_tokens() == 0
    with pytest.raises(Problem, match="budget_exceeded"):
        Budget().add("ui_generator", 1, settings.max_output_tokens + 1)


def test_first_stream_message_waits_for_complete_object():
    from ai_engine.llm_client import first_stream_message

    prefix = '{"messages":[{"version":"1.0","createSurface":{"surfaceId":"main"}}'
    for end in range(len(prefix) + 1):
        assert first_stream_message(prefix[:end]) is None
    assert first_stream_message(prefix + ',') == {
        "version": "1.0", "createSurface": {"surfaceId": "main"},
    }
    assert first_stream_message('{"summary":"messages","messages":[]}') is None


@pytest.mark.asyncio
async def test_preview_emitted_before_model_finishes():
    import asyncio
    from contextlib import aclosing

    from ai_engine.agent_loop import run_agent_loop
    from ai_engine.config import AISettings

    catalog = get_catalog()
    release = asyncio.Event()
    message = {"version": "1.0", "createSurface": {
        "surfaceId": "main", "catalogId": catalog.catalog_id,
        "components": [{"id": "root", "component": "Text", "text": "Готовый раздел"}],
    }}

    class Client:
        supports_preview = True

        async def complete_json(self, *, role, **kwargs):
            if role == "analyst":
                return {"domain": "custom", "intent": "plan"}, {}
            kwargs["on_message"](message)
            await release.wait()
            return {"messages": [message], "summary": "Готово"}, {}

    async with aclosing(run_agent_loop(
        AgentRequest(session_id="test", query="Составь распорядок"),
        settings=AISettings(), llm_client=Client(), catalog=catalog,
    )) as stream:
        async with asyncio.timeout(5):
            seen = []
            async for event in stream:
                seen.append(event.type)
                if event.type == "a2ui_preview":
                    assert not release.is_set()
                    release.set()
            assert seen.index("a2ui_preview") < seen.index("a2ui_spec")
