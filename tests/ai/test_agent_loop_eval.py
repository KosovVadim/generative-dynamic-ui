"""End-to-end Agent Loop tests across multiple universal domains using A2UI 1.0 + MockLLMClient."""

from pathlib import Path

import pytest

from ai_engine.agent_loop import run_agent_loop
from ai_engine.config import AISettings, ROOT_DIR
from ai_engine.llm_client import LLMOutputParseError, MockLLMClient
from ai_engine.schemas import AgentRequest
from rag.retriever import LocalVectorRetriever


async def test_ui_can_recover_after_consuming_first_attempt_limit():
    limits = []

    class TruncatedClient(MockLLMClient):
        async def complete_json(self, **kwargs):
            if kwargs["role"] == "analyst":
                return {"domain": "education", "intent": "study"}, {"input_tokens": 400, "output_tokens": 100}
            limits.append(kwargs["max_tokens"])
            if len(limits) == 1:
                raise LLMOutputParseError("length", usage={"input_tokens": 2100, "output_tokens": limits[0]})
            return await super().complete_json(**kwargs)

    events = [event async for event in run_agent_loop(
        AgentRequest(session_id="length", query="Plan my week"),
        settings=AISettings(llm_provider="mock"),
        llm_client=TruncatedClient(),
    )]
    assert len(limits) == 2 and limits[1] >= 800 and sum(limits) == 2300
    assert any(event.type == "a2ui_spec" for event in events)


@pytest.mark.parametrize("root_id,valid", [("root", True), ("other", False)])
async def test_explicit_surface_root(root_id, valid):
    class ExplicitRootClient(MockLLMClient):
        async def complete_json(self, **kwargs):
            payload, usage = await super().complete_json(**kwargs)
            if kwargs["role"] == "ui_generator":
                payload["messages"][0]["createSurface"]["rootId"] = root_id
            return payload, usage

    events = [event async for event in run_agent_loop(
        AgentRequest(session_id="root-test", query="Сравни два тарифа"),
        settings=AISettings(llm_provider="mock"),
        llm_client=ExplicitRootClient(),
    )]
    specs = [event.payload for event in events if event.type == "a2ui_spec"]
    assert bool(specs) == valid
    if valid:
        assert "rootId" not in specs[0]["messages"][0]["createSurface"]
    else:
        assert any(event.type == "error" for event in events)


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
