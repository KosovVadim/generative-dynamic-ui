import json
from unittest.mock import AsyncMock

import httpx
import pytest
from jsonschema import Draft202012Validator

from ai_engine.catalog import get_catalog
from ai_engine.config import AISettings
from ai_engine.llm_client import create_llm_client, LLMOutputParseError
from ai_engine.response_schema import projected_catalog, ui_schema
from ai_engine.schemas import AgentRequest, AnalysisResult
from ai_engine.token_budget import TokenBudgetManager
from ai_engine.ui_generator import run_ui_generator
from backend.team_agent import check_candidate


def payload(key="root", value=False):
    return {"messages": [{"version": "1.0", "createSurface": {
        "surfaceId": "my-view", "catalogId": get_catalog().catalog_id,
        "components": [{"id": key, "component": "CheckBox", "label": "Item",
                        "value": {"@path": "/user/done"}}],
        "dataModel": {"user": {"done": value}},
    }}], "summary": "", "citations": []}


def test_subset_schema_and_renderer():
    request = AgentRequest(session_id="test", query="Checklist")
    analysis = AnalysisResult(domain="custom", intent="list", suggested_components=["CheckBox", "Unknown"])
    view = projected_catalog(get_catalog(), analysis, request)
    assert view.catalog_id == get_catalog().catalog_id
    assert "CheckBox" in view.components and "Unknown" not in view.components
    assert "Timer" not in view.components and "Timer" in get_catalog().components
    shape = ui_schema(view)
    Draft202012Validator.check_schema(shape)
    validator = Draft202012Validator(shape)
    assert validator.is_valid(payload())
    assert not check_candidate({}, payload()["messages"])
    for bad in ["bad-name", "34id"]:
        assert not validator.is_valid(payload(bad))
        assert check_candidate({}, payload(bad)["messages"])
    assert check_candidate({}, payload(value={"done": False})["messages"])
    request.current_ui_spec = {"components": {"t": {"component": "Timer"}}}
    assert "Timer" in projected_catalog(get_catalog(), analysis, request).components


async def test_reserve_repair_and_preserve_catalog():
    client = AsyncMock(supports_schema=True)
    client.complete_json.return_value = (payload(), {"input_tokens": 11000, "output_tokens": 1000})
    cfg = AISettings(_env_file=None, llm_provider="proxyapi", max_input_tokens=42000)
    budget = TokenBudgetManager(max_input_tokens=cfg.max_input_tokens)
    budget.record_call(900, 200)
    for feedback in (None, ["missing"]):
        await run_ui_generator(
            AgentRequest(session_id="test", query="Checklist"),
            AnalysisResult(domain="custom", intent="list", suggested_components=["CheckBox"]),
            get_catalog(), [], {}, client, budget, validation_feedback=feedback,
        )
        call = client.complete_json.await_args.kwargs
        assert "components_CheckBox" in call["response_schema"]["$defs"]
        assert "components_Timer" not in call["response_schema"]["$defs"]
        assert "Timer:" not in call["user_prompt"]
    assert budget.remaining_calls() == 0


@pytest.mark.parametrize("stream", [True, False])
async def test_responses_transport(stream):
    cfg = AISettings(_env_file=None, llm_provider="proxyapi", proxyapi_api_key="test-key")
    client = create_llm_client(cfg)
    await client.client.aclose()
    results = []
    def handler(request):
        assert str(request.url) == "https://api.proxyapi.ru/v1/responses"
        body = json.loads(request.content)
        assert body["text"]["format"]["strict"] is True
        assert body["stream"] is stream
        raw = json.dumps(payload())
        answer = {"status": "completed", "usage": {"input_tokens": 123, "output_tokens": 10}}
        if stream:
            events = [{"type": "response.output_text.delta", "delta": raw},
                      {"type": "response.completed", "response": answer}]
            return httpx.Response(200, headers={"content-type": "text/event-stream"},
                                  text="".join("data: "+json.dumps(e)+"\n\n" for e in events))
        answer["output"] = [{"type": "message", "content": [{"type": "output_text", "text": raw}]}]
        return httpx.Response(200, json=answer)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as transport:
        client.client = transport
        obj, usage = await client.complete_json("ui_generator", "system", "user", response_schema={"type": "object"},
                                                on_message=results.append if stream else None)
        assert obj == payload() and usage["input_tokens"] == 123
        assert results == (payload()["messages"] if stream else [])


async def test_incomplete_stream_is_not_committed():
    cfg = AISettings(_env_file=None, llm_provider="proxyapi", proxyapi_api_key="test-key")
    client = create_llm_client(cfg)
    await client.client.aclose()
    def handler(request):
        return httpx.Response(200, json={"status": "incomplete", "usage": {"output_tokens": 42}})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as transport:
        client.client = transport
        with pytest.raises(LLMOutputParseError) as err:
            await client.complete_json("analyst", "system", "user")
        assert err.value.usage["output_tokens"] == 42


def test_new_workspace_requires_one_initialized_surface():
    schema = ui_schema(get_catalog(), creating=True)
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    assert validator.is_valid(payload())
    for key in ("components", "dataModel"):
        incomplete = payload()
        del incomplete["messages"][0]["createSurface"][key]
        assert not validator.is_valid(incomplete)
    duplicate = payload()
    duplicate["messages"] *= 2
    assert not validator.is_valid(duplicate)


async def test_completed_output_repairs_lost_stream_delta():
    cfg = AISettings(_env_file=None, llm_provider="proxyapi", proxyapi_api_key="test-key")
    client = create_llm_client(cfg)
    await client.client.aclose()

    def handler(request):
        raw = json.dumps(payload())
        events = [{"type": "response.output_text.delta", "delta": raw[:-10]},
                  {"type": "response.completed", "response": {"status": "completed", "output": [
                      {"type": "message", "content": [{"type": "output_text", "text": raw}]}]}}]
        return httpx.Response(200, headers={"content-type": "text/event-stream"},
                              text="".join("data: "+json.dumps(e)+"\n\n" for e in events))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as transport:
        client.client = transport
        result, _ = await client.complete_json("ui_generator", "system", "user",
                                               response_schema={"type": "object"}, on_message=lambda _: None)
        assert result == payload()


async def test_grounding_contract_only_allows_included_documents():
    from ai_engine.proxyapi import _analyst_schema
    from ai_engine.schemas import SourceRef

    assert "rag_queries" in _analyst_schema()["required"]
    client = AsyncMock(supports_schema=True)
    client.complete_json.return_value = (payload(), {"input_tokens": 9000, "output_tokens": 800})
    for sid in ("real", "another"):
        sources = [SourceRef(source_id="excluded", doc_id="a", title="A", excerpt="abc " * 40000),
                   SourceRef(source_id=sid, doc_id="b", title="B", page=2, excerpt="proof")]
        await run_ui_generator(
            AgentRequest(session_id="test", query="Read local documents [excluded] (a, page 1)"),
            AnalysisResult(domain="custom", intent="list", suggested_components=["CheckBox"]),
            get_catalog(), sources, {}, client, TokenBudgetManager(max_input_tokens=42000),
        )
        call = client.complete_json.await_args.kwargs
        citations = call["response_schema"]["properties"]["citations"]
        assert citations["items"]["properties"]["source_id"]["enum"] == [sid]
        assert "proof" in call["user_prompt"]
