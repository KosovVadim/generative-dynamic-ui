"""Regression tests for PR 1: retries, budget accounting, cancel, timeout, editing, and surfaceId."""

import asyncio
from pathlib import Path

import pytest

from ai_engine.a2ui_validator import A2UIValidator
from ai_engine.agent_loop import run_agent_loop
from ai_engine.catalog import get_catalog
from ai_engine.config import AISettings
from ai_engine.context_builder import _prompt_components
from ai_engine.llm_client import LLMOutputParseError
from ai_engine.schemas import AgentRequest
from rag.retriever import LocalVectorRetriever


async def test_repair_after_truncated_first_attempt(tmp_path: Path) -> None:
    cat = get_catalog()

    class TruncatedOnceLLM:
        def __init__(self) -> None:
            self.calls = 0

        async def complete_json(self, role, system_prompt, user_prompt, max_tokens=1500, **kwargs):
            self.calls += 1
            if role == "analyst":
                return {"domain": "custom", "intent": "список покупок", "rag_queries": []}, {
                    "input_tokens": 200,
                    "output_tokens": 80,
                }
            if self.calls == 2:
                raise LLMOutputParseError(
                    "Malformed JSON from ui_generator (finish_reason=length)",
                    usage={"input_tokens": 800, "output_tokens": 700},
                )
            return {
                "summary": "Список покупок готов",
                "citations": [],
                "messages": [
                    {
                        "version": "1.0",
                        "createSurface": {
                            "surfaceId": "main",
                            "catalogId": cat.catalog_id,
                            "components": [
                                {"id": "root", "component": "Column", "children": ["t"]},
                                {"id": "t", "component": "Text", "text": "Хлеб"},
                            ],
                        },
                    }
                ],
            }, {"input_tokens": 900, "output_tokens": 300}

    settings = AISettings(llm_provider="mock", rag_index_path=tmp_path / "idx.json")
    retriever = LocalVectorRetriever(tmp_path / "idx.json")
    events = [
        ev
        async for ev in run_agent_loop(
            AgentRequest(session_id="s1", query="Список покупок"),
            settings=settings,
            llm_client=TruncatedOnceLLM(),
            retriever=retriever,
        )
    ]
    types = [e.type for e in events]
    assert "a2ui_spec" in types
    usage_ev = next(e for e in events if e.type == "usage")
    assert usage_ev.payload["calls_count"] == 3
    assert usage_ev.payload["output_tokens"] == 1080


async def test_analyst_parse_error_still_records_tokens(tmp_path: Path) -> None:
    class BrokenAnalystLLM:
        async def complete_json(self, role, system_prompt, user_prompt, max_tokens=1500, **kwargs):
            raise LLMOutputParseError(
                "Malformed JSON from analyst",
                usage={"input_tokens": 310, "output_tokens": 95},
            )

    settings = AISettings(llm_provider="mock", rag_index_path=tmp_path / "idx.json")
    retriever = LocalVectorRetriever(tmp_path / "idx.json")
    events = [
        ev
        async for ev in run_agent_loop(
            AgentRequest(session_id="s2", query="Тест"),
            settings=settings,
            llm_client=BrokenAnalystLLM(),
            retriever=retriever,
        )
    ]
    usage_ev = next(e for e in events if e.type == "usage")
    assert usage_ev.payload["calls_count"] == 1
    assert usage_ev.payload["input_tokens"] == 310
    assert usage_ev.payload["output_tokens"] == 95


async def test_cancellation_stops_in_flight_call_and_prevents_further_calls(tmp_path: Path) -> None:
    calls = 0
    cancel = asyncio.Event()

    class SlowLLM:
        async def complete_json(self, role, system_prompt, user_prompt, max_tokens=1500, **kwargs):
            nonlocal calls
            calls += 1
            cancel.set()
            await asyncio.sleep(5)
            return {}, {"input_tokens": 100, "output_tokens": 10}

    settings = AISettings(llm_provider="mock", rag_index_path=tmp_path / "idx.json")
    retriever = LocalVectorRetriever(tmp_path / "idx.json")
    events = [
        ev
        async for ev in run_agent_loop(
            AgentRequest(session_id="s3", query="Тест отмены"),
            settings=settings,
            llm_client=SlowLLM(),
            retriever=retriever,
            cancel_event=cancel,
        )
    ]
    err_ev = next(e for e in events if e.type == "error")
    assert err_ev.payload["code"] == "cancelled"
    assert calls == 1


async def test_timeout_emits_timeout_error(tmp_path: Path) -> None:
    class HangingLLM:
        async def complete_json(self, role, system_prompt, user_prompt, max_tokens=1500, **kwargs):
            await asyncio.sleep(5)
            return {}, {"input_tokens": 100, "output_tokens": 10}

    settings = AISettings(
        llm_provider="mock",
        rag_index_path=tmp_path / "idx.json",
        request_timeout_seconds=0.1,
    )
    retriever = LocalVectorRetriever(tmp_path / "idx.json")
    events = [
        ev
        async for ev in run_agent_loop(
            AgentRequest(session_id="s4", query="Тест таймаута"),
            settings=settings,
            llm_client=HangingLLM(),
            retriever=retriever,
        )
    ]
    err_ev = next(e for e in events if e.type == "error")
    assert err_ev.payload["code"] == "timeout"


async def test_flight_edit_on_main_surface_uses_main_surface_id(tmp_path: Path) -> None:
    cat = get_catalog()

    class EditFlightMainLLM:
        async def complete_json(self, role, system_prompt, user_prompt, max_tokens=1500, **kwargs):
            if role == "analyst":
                return {
                    "domain": "flights",
                    "intent": "Обновить дату перелёта",
                    "rag_queries": [],
                    "needs_flights_tool": True,
                    "flight_params": {"origin": "Москва", "destination": "Стамбул", "depart_date": "2027-02-01"},
                }, {"input_tokens": 200, "output_tokens": 80}
            return {
                "summary": "Обновлены даты",
                "citations": [],
                "messages": [
                    {
                        "version": "1.0",
                        "updateDataModel": {"surfaceId": "main", "path": "/user/date", "value": "2027-02-01"},
                    }
                ],
            }, {"input_tokens": 400, "output_tokens": 120}

    existing_ui = {
        "surfaceId": "main",
        "catalogId": cat.catalog_id,
        "components": {
            "root": {"id": "root", "component": "Column", "children": ["lbl"]},
            "lbl": {"id": "lbl", "component": "Text", "text": "Перелёты"},
        },
    }
    settings = AISettings(llm_provider="mock", rag_index_path=tmp_path / "idx.json")
    retriever = LocalVectorRetriever(tmp_path / "idx.json")
    events = [
        ev
        async for ev in run_agent_loop(
            AgentRequest(
                session_id="s5",
                query="Поменяй дату на 1 февраля",
                current_ui_spec=existing_ui,
                current_data_model={"rows": [{"id": str(i)} for i in range(150)]},
            ),
            settings=settings,
            llm_client=EditFlightMainLLM(),
            retriever=retriever,
        )
    ]
    spec_ev = next(e for e in events if e.type == "a2ui_spec")
    msgs = spec_ev.payload["messages"]
    assert all(m[next(k for k in m if k != "version")]["surfaceId"] == "main" for m in msgs)


def test_dynamic_intent_expands_comparison_with_slider() -> None:
    comps = _prompt_components("comparison", editing=False, query="Сравни тарифы со слайдером порога")
    assert comps is not None
    assert "Slider" in comps
    assert "Table" in comps


def test_validator_rejects_non_uax31_component_id() -> None:
    validator = A2UIValidator(get_catalog())
    pkg = {
        "version": "1.0",
        "createSurface": {
            "surfaceId": "main",
            "catalogId": validator.catalog.catalog_id,
            "components": [
                {"id": "root", "component": "Column", "children": ["picks-title"]},
                {"id": "picks-title", "component": "Text", "text": "Title"},
            ],
            "dataModel": {"user": {}},
        },
    }
    res = validator.validate({"summary": "test", "citations": [], "messages": [pkg]}, [])
    assert not res.valid
    assert any("picks-title" in err and "UAX #31" in err for err in res.errors)


def _surface(validator, *components, state=None):
    return {
        "version": "1.0",
        "createSurface": {
            "surfaceId": "main",
            "catalogId": validator.catalog.catalog_id,
            "dataModel": state or {},
            "components": [
                {"id": "root", "component": "Column", "children": [components[0]["id"]]},
                *components,
            ],
        },
    }


def test_metric_prompt_and_schema_agree_on_weight():
    catalog = get_catalog()
    prompt = catalog.to_compact_prompt_spec({"Metric"})
    assert "no weight property" in prompt
    validator = A2UIValidator(catalog)
    metric = {"id": "total", "component": "Metric", "label": "Итого", "value": "2000 ₽"}
    assert validator.validate({"messages": [_surface(validator, metric)]}, []).valid
    invalid = validator.validate({"messages": [_surface(validator, {**metric, "weight": 1})]}, [])
    assert not invalid.valid
    assert any("weight" in error for error in invalid.errors)


@pytest.mark.parametrize("call_key, target, valid", [
    ("@call", "/user/choice", True),
    ("call", "/user/choice", False),
    ("@call", "/fixed/choice", False),
    ("@call", "/user/missing", False),
])
def test_button_needs_schema_call_and_initialized_user_target(call_key, target, valid):
    validator = A2UIValidator(get_catalog())
    button = {
        "id": "pick",
        "component": "Button",
        "child": "label",
        "action": {"functionCall": {call_key: "setValue", "args": {"target": target, "value": "cafe"}}},
    }
    label = {"id": "label", "component": "Text", "text": "Кафе"}
    message = _surface(validator, button, label, state={"user": {"choice": "home"}})
    result = validator.validate({"messages": [message]}, [])
    assert result.valid is valid, result.errors


def test_action_targets_resolve_against_saved_state_and_all_turn_updates():
    validator = A2UIValidator(get_catalog())
    components = {"root": {"id": "root", "component": "Button", "child": "label"}}
    components["label"] = {"id": "label", "component": "Text", "text": "Обновить"}
    button = {
        **components["root"],
        "action": {"functionCall": {"@call": "applyAssignments", "args": {"steps": [
            {"target": "/user/choice", "value": "cafe"},
            {"target": "/user/guests", "value": 8},
        ]}}},
    }
    change = {"version": "1.0", "updateComponents": {"surfaceId": "main", "components": [button]}}
    data = {"surfaceId": "main", "path": "/user/guests", "value": 6}
    update = {"version": "1.0", "updateDataModel": data}
    saved = {"user": {"choice": "home"}}
    existing = {"existing_surfaces": {"main"}, "existing_components": components, "existing_data_model": saved}
    assert validator.validate({"messages": [change, update]}, [], **existing).valid
    assert saved == {"user": {"choice": "home"}}

    missing = validator.validate({"messages": [change]}, [], **existing)
    assert not missing.valid
    assert any("/user/guests" in error for error in missing.errors)

    remove = {"version": "1.0", "updateDataModel": {**data, "path": "/user/choice", "value": None}}
    deleted = validator.validate({"messages": [change, update, remove]}, [], **existing)
    assert not deleted.valid
    assert any("/user/choice" in error for error in deleted.errors)


def test_select_shorthand_emits_canonical_binding():
    validator = A2UIValidator(get_catalog())
    select = {
        "id": "format",
        "component": "Select",
        "label": "Формат",
        "value": "/user/choice",
        "options": [{"id": "home", "label": "Дома"}],
    }
    message = _surface(validator, select, state={"user": {"choice": "home"}})
    result = validator.validate({"messages": [message]}, [])
    assert result.valid, result.errors
    clean = result.sanitized_spec["messages"][0]["createSurface"]["components"][1]
    assert clean["value"] == {"@path": "/user/choice"}
    assert select["value"] == "/user/choice"


def test_relative_writable_binding_requires_user_template():
    validator = A2UIValidator(get_catalog())
    checkbox = {"id": "check", "component": "CheckBox", "label": "Готово", "value": {"@path": "done"}}
    items = {"id": "items", "component": "List", "children": {"componentId": "check", "path": "/user/items"}}
    state = {"user": {"items": [{"id": "one", "done": False}]}}
    result = validator.validate({"messages": [_surface(validator, items, checkbox, state=state)]}, [])
    assert result.valid, result.errors
    result = validator.validate({"messages": [_surface(validator, checkbox)]}, [])
    assert not result.valid
    assert any("relative writable path" in error for error in result.errors)
