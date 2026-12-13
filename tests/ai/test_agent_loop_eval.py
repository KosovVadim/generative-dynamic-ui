"""End-to-end Agent Loop tests across multiple universal domains using A2UI 1.0 + MockLLMClient."""

from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from ai_engine.agent_loop import run_agent_loop
from ai_engine.analyst import run_analyst
from ai_engine.config import AISettings, ROOT_DIR
from ai_engine.llm_client import MockLLMClient
from ai_engine.schemas import AgentRequest
from ai_engine.token_budget import TokenBudgetManager
from backend.canvas import apply_messages
from rag.retriever import LocalVectorRetriever
from shared.clarification import Clarification


@pytest.mark.parametrize(
    "query,expected_domain,expect_flights_tool",
    [
        ("Спланируй бюджет корпоратива на 30 человек до 150000 рублей", "budget", False),
        ("Распредели 8 задач между 4 разработчиками по загрузке", "workload", False),
        ("Подбери перелёт Москва - Стамбул на 15 января", "travel", True),
        ("Сделай таблицу сравнения двух тарифов интернета", "custom", False),
    ],
)
async def test_universal_agent_loop_domains(
    tmp_path: Path,
    query: str,
    expected_domain: str,
    expect_flights_tool: bool,
) -> None:
    retriever = LocalVectorRetriever(tmp_path / "rag_index.json")
    retriever.build_from_dir(ROOT_DIR / "data" / "docs")

    settings = AISettings(llm_provider="mock", rag_index_path=tmp_path / "rag_index.json")
    req = AgentRequest(session_id="eval-1", query=query)

    events = [ev async for ev in run_agent_loop(req, settings=settings, llm_client=MockLLMClient(), retriever=retriever)]
    event_types = [e.type for e in events]

    assert "analysis" in event_types
    assert "a2ui_spec" in event_types, [e.payload for e in events if e.type == "error"]
    assert "usage" in event_types
    assert "done" in event_types

    analysis_ev = next(e for e in events if e.type == "analysis")
    assert analysis_ev.payload["domain"] == expected_domain

    spec_ev = next(e for e in events if e.type == "a2ui_spec")
    messages = spec_ev.payload["messages"]
    assert len(messages) >= 1
    assert messages[0]["version"] == "1.0"
    assert "createSurface" in messages[0]

    if expect_flights_tool:
        assert "tool_result" in event_types
        update_msgs = [m for m in messages if "updateDataModel" in m]
        assert update_msgs and len(update_msgs[-1]["updateDataModel"]["value"]) > 0
    else:
        assert "tool_result" not in event_types

    usage_ev = next(e for e in events if e.type == "usage")
    assert usage_ev.payload["calls_count"] == 2
    assert usage_ev.payload["input_tokens"] <= 6000
    assert usage_ev.payload["output_tokens"] <= 2400


async def test_personal_birthday_without_details_asks_for_city_before_generating():
    client = AsyncMock()
    client.complete_json.return_value = (
        {"domain": "event_planning", "intent": "Спланировать день рождения", "missing_fields": ["гости", "бюджет"]},
        {},
    )
    request = AgentRequest(session_id="personal-birthday", query="Привет, помоги спланировать мой др")
    events = [event async for event in run_agent_loop(request, llm_client=client)]

    clarification = next(event for event in events if event.type == "clarification")
    assert clarification.payload["plan"]
    assert clarification.payload["question"] == "В каком городе планируете отметить день рождения?"
    assert not any(event.type in {"error", "sources", "a2ui_spec"} for event in events)
    assert [call.kwargs["role"] for call in client.complete_json.await_args_list] == ["analyst"]


@pytest.mark.parametrize("after_clarification", [True, False])
async def test_demo_flights_produce_comparison_after_clarification_or_failed_generation(after_clarification):
    client = AsyncMock()
    analysis = {
        "domain": "travel", "intent": "Сравнить перелёты туда и обратно", "continues_task": True,
        "needs_flights_tool": True, "parameters": {"return_date": "30 мая"},
        "flight_params": {"origin": "Томск", "destination": "Астана", "depart_date": "20 мая", "passengers": 2},
    }
    client.complete_json.side_effect = [(analysis, {}), ({"messages": []}, {}), ({"messages": []}, {})]
    request = AgentRequest(
        session_id="flight-result", query="30 мая",
        previous_clarification=(
            Clarification(plan="Сравню варианты.", question="Когда обратно?") if after_clarification else None
        ),
    )
    events = [event async for event in run_agent_loop(request, llm_client=client)]
    spec = next(event.payload for event in events if event.type == "a2ui_spec")
    saved = apply_messages({}, spec["messages"])

    expected_roles = ["analyst"] if after_clarification else ["analyst", "ui_generator", "ui_generator"]
    assert [call.kwargs["role"] for call in client.complete_json.await_args_list] == expected_roles
    assert saved["components"]["offers"]["rows"] == {"@path": "/server/offers"}
    assert all(offer["is_demo"] for offer in saved["state"]["server"]["offers"])
    assert "Обратный перелёт на 30 мая в таблицу не входит." in spec["summary"]


@pytest.mark.parametrize(("query", "parameters"), [
    ("Привет, помоги спланировать мой др в Томске", {"city": "Томск"}),
    ("Привет, помоги спланировать мой др", {"city": "Томск"}),
    ("Помоги спланировать мой др, нужен универсальный шаблон", {}),
])
async def test_birthday_with_known_city_or_template_does_not_add_a_question(query, parameters):
    client = AsyncMock()
    client.complete_json.return_value = (
        {"domain": "event_planning", "intent": "Спланировать день рождения", "parameters": parameters},
        {},
    )
    request = AgentRequest(session_id="birthday-starting-point", query=query)
    analysis = await run_analyst(request, client, TokenBudgetManager())

    assert analysis.clarification is None
