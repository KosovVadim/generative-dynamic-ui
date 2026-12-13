"""Adapter from the team's Python Agent Loop and MCP tools to the workbench port."""

import asyncio
import hashlib
import re
import time
from collections import defaultdict
from contextlib import aclosing
from functools import cached_property

from mcp import Client

from ai_engine.agent_loop import run_agent_loop
from ai_engine.catalog import get_catalog
from ai_engine.config import AISettings
from ai_engine.llm_client import AIStarLLMClient, create_llm_client
from ai_engine.schemas import AgentRequest, SourceRef
from mcp_server.server import create_mcp_server
from shared.clarification import Clarification

from .contracts import Evidence, Failure, Preview, Result, Search, Stage, Usage
from .domain import Problem
from .runs import log


def _validation_issue(error):
    """Keep useful diagnostics without logging arbitrary values from schema errors."""
    if "finish_reason=length" in error:
        return "model output truncated"
    if error.startswith("Malformed JSON"):
        return "malformed model JSON"
    if error.startswith("Invalid event proposal fields:"):
        return "event proposal is missing required fields or has invalid values"
    if "is missing initial value in dataModel" in error:
        return "missing initial value for an input or action target"
    if "not connected to any result or action" in error:
        return "filter has no connected result or action"
    if "relative writable path" in error or "invalid writable path" in error:
        return "invalid writable binding"
    if "schema error" in error:
        return "invalid A2UI message envelope"
    if "unreachable orphan components" in error:
        return "component tree contains nodes unreachable from root"
    if "references missing child" in error:
        return "component tree references a missing child"
    if "must be a valid UAX #31 identifier" in error:
        return "component ID is not a valid identifier"
    if "unknown component" in error:
        return "component not registered in the catalog"
    if "unexpected catalogId" in error:
        return "surface catalog ID does not match the active catalog"
    if "data model" in error and "(updateDataModel)" in error:
        return "invalid data model update"
    component = re.match(r"^Component '[^']+' \((\w+)\)", error)
    if component:
        name = component[1]
        if "Unevaluated properties" in error:
            if "'weight'" in error:
                return f"{name}: unsupported weight property"
            return f"{name}: unsupported properties"
        return f"{name}: schema mismatch"
    return "A2UI validation failed"


class MeteredClient:
    def __init__(self, client, model):
        self.client = client
        self.model = model
        self.events = []

    @property
    def supports_preview(self):
        return isinstance(self.client, AIStarLLMClient)

    async def complete_json(self, *, role, **kwargs):
        started = time.monotonic()
        usage = {}
        status = "error"
        try:
            result, usage = await self.client.complete_json(role=role, **kwargs)
            status = "ok"
            return result, usage
        except Exception as exc:
            usage = getattr(exc, "usage", {})
            raise
        finally:
            self.events.append(
                Usage(
                    type="usage",
                    stage=role,
                    model=self.model,
                    status=status,
                    input_tokens=usage.get("input_tokens"),
                    output_tokens=usage.get("output_tokens"),
                    ms=round((time.monotonic() - started) * 1000),
                )
            )


def keep_defaults(fresh, saved):
    """Existing fields win over re-emitted initialization defaults."""
    if isinstance(fresh, dict) and isinstance(saved, dict):
        return {**fresh, **{k: keep_defaults(fresh.get(k), v) for k, v in saved.items()}}
    return saved


def reconcile(messages, current, *, after_clarification=False):
    if not current or not messages:
        return messages
    if "createSurface" not in messages[0]:
        existing = current.get("components", {})
        if after_clarification and any(
            node["id"] not in existing
            for message in messages
            for node in message.get("updateComponents", {}).get("components", [])
        ):
            # Adding a confirmed detail does not need to redefine existing controls.
            updates = []
            for message in messages:
                change = message.get("updateComponents")
                if not change:
                    updates.append(message)
                    continue
                nodes = []
                for node in change["components"]:
                    old = existing.get(node["id"], {})
                    if old.get("component") == node["component"]:
                        actions = {
                            key: old[key] for key in ("action", "addAction", "removeAction", "submitAction")
                            if key in old
                        }
                        node = {**node, **actions}
                    nodes.append(node)
                updates.append({**message, "updateComponents": {**change, "components": nodes}})
            return updates
        return messages
    create = dict(messages[0]["createSurface"])
    if create["surfaceId"] == current["surfaceId"]:
        create["dataModel"] = keep_defaults(create.get("dataModel", {}), current["state"])
    return [
        {
            "version": current.get("version", "v0.9.1"),
            "deleteSurface": {"surfaceId": current["surfaceId"]},
        },
        {"version": "1.0", "createSurface": create},
        *messages[1:],
    ]


class TeamAgent:
    protocol_version = "1.0"

    def __init__(self, documents, remote_mcp=None):
        self.settings = AISettings()
        self.documents = documents
        self.remote_mcp = remote_mcp
        self._server = None
        self._lock = asyncio.Lock()

    @cached_property
    def originals(self):
        registry = {}
        for path in self.settings.rag_docs_dir.rglob("*"):
            if path.is_file() and path.suffix.lower() in (".pdf", ".md", ".txt", ".markdown"):
                if path.stem in registry:
                    raise Problem("ambiguous_source")
                registry[path.stem] = path
        return registry

    async def search(self, query, top_k):
        target = self.remote_mcp
        if not target:
            async with self._lock:
                if self._server is None:
                    self._server = await asyncio.to_thread(create_mcp_server)
            target = self._server
        async with Client(str(target) if self.remote_mcp else target) as client:
            response = await client.call_tool("search_docs", {"query": query, "top_k": top_k})
        data = response.structured_content
        if (
            response.is_error
            or not isinstance(data, dict)
            or data.get("status") not in ("ok", "empty")
        ):
            raise Problem("search_unavailable")
        return [SourceRef.model_validate(row) for row in data["results"]]

    def evidence(self, raw):
        hit = SourceRef.model_validate(raw)
        path = self.originals.get(hit.doc_id)
        if path is None:
            raise Problem("source_unavailable")
        digest = self.documents.register(path)
        key = hashlib.sha256(hit.source_id.encode()).hexdigest()
        return Evidence(
            id=key,
            version=digest,
            title=hit.title,
            page=hit.page,
            section=hit.section,
            excerpt=hit.excerpt,
        )

    async def stream(self, context):
        cfg = self.settings
        preferences = defaultdict(list)
        for record in context["preferences"]:
            preferences[record["category"]].append(record["value"])
        current = context["canvas"]
        request = AgentRequest(
            query=context["message"],
            session_id=context["chat_id"],
            user_id=context["profile_id"],
            preferences=dict(preferences),
            params_version=context["revision"],
            history=context["history"],
            previous_clarification=context.get("previous_clarification"),
            current_ui_spec={k: v for k, v in current.items() if k != "state"} or None,
            current_data_model=current.get("state"),
        )
        base = create_llm_client(cfg)
        meter = MeteredClient(base, "mock" if cfg.llm_provider == "mock" else cfg.ai_star_model)
        spec = None
        failure = None
        clarification = None
        continued = False
        refs = {}
        flight_params = None
        stages = {
            "analyzing": "analyzing",
            "retrieving_docs": "searching",
            "generating_ui": "generating",
        }

        async def search_docs(query, top_k):
            start = time.monotonic()
            status = "error"
            try:
                results = await self.search(query, top_k)
                status = "ok"
                return results
            finally:
                meter.events.append(
                    Usage(
                        type="usage",
                        stage="search_docs",
                        status=status,
                        ms=round((time.monotonic() - start) * 1000),
                    )
                )

        try:
            async with aclosing(
                run_agent_loop(
                    request,
                    settings=cfg,
                    llm_client=meter,
                    catalog=get_catalog(),
                    search_docs=search_docs,
                )
            ) as stream:
                async for event in stream:
                    for recorded in meter.events:
                        yield recorded
                    meter.events.clear()
                    payload = event.payload
                    if event.type == "status" and payload["stage"] in stages:
                        yield Stage(type="stage", name=stages[payload["stage"]])
                    elif event.type == "status" and payload["stage"] == "validation_retry":
                        log(
                            trace_id=context.get("trace_id"),
                            agent_trace_id=event.trace_id,
                            stage="validating_ui",
                            attempt=payload["attempt"],
                            status="invalid",
                            errors=list(dict.fromkeys(map(_validation_issue, payload["errors"])))[:8],
                        )
                    elif event.type == "analysis":
                        continued = bool(request.previous_clarification and payload.get("continues_task"))
                        if payload.get("needs_flights_tool"):
                            flight_params = payload.get("flight_params", {})
                    elif event.type == "sources":
                        for raw in payload["sources"]:
                            refs[raw["source_id"]] = await asyncio.to_thread(self.evidence, raw)
                        yield Search(type="retrieval", hits=list(refs.values()))
                    elif event.type == "a2ui_preview":
                        yield Preview(type="preview", a2ui=payload["messages"], provisional=True)
                    elif event.type == "a2ui_spec":
                        spec = payload
                    elif event.type == "clarification":
                        clarification = Clarification.model_validate(payload)
                    elif event.type == "error":
                        failure = {
                            "timeout": "timeout",
                            "budget_exceeded": "budget_exceeded",
                            "validation_failed": "invalid_ui",
                            "search_unavailable": "search_unavailable",
                        }.get(payload["code"], "model_error")
        finally:
            if isinstance(base, AIStarLLMClient):
                await base.client.close()
        if not failure and clarification:
            yield Result(type="result", answer=clarification.as_answer(), clarification=clarification)
            return
        if failure or spec is None:
            yield Failure(type="error", code=failure or "model_error")
            return
        answer = spec["summary"] or "Интерфейс готов."
        if cfg.llm_provider == "mock":
            answer = "Демонстрационный режим. " + answer
        messages = reconcile(spec["messages"], current, after_clarification=continued)
        if flight_params is not None:
            sid = next(
                (m["createSurface"]["surfaceId"] for m in messages if "createSurface" in m),
                current.get("surfaceId"),
            )
            if sid:
                messages.append(
                    {
                        "version": "1.0",
                        "updateDataModel": {
                            "surfaceId": sid,
                            "path": "/server/flightParams",
                            "value": flight_params,
                        },
                    }
                )
        yield Result(
            type="result",
            answer=answer,
            a2ui=messages,
            citations=[refs[c["source_id"]].id for c in spec["citations"]],
            keep_canvas_on_empty_search=True,
        )
