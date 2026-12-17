"""Adapter from the team's Python Agent Loop and MCP tools to the workbench port."""

import asyncio
import hashlib
import logging
import re
import time
from collections import defaultdict
from contextlib import aclosing
from functools import cached_property

from mcp import Client

from ai_engine.a2ui_validator import A2UIValidator
from ai_engine.agent_loop import run_agent_loop
from ai_engine.catalog import get_catalog
from ai_engine.config import AISettings
from ai_engine.llm_client import OpenAICompatibleClient, create_llm_client
from ai_engine.schemas import AgentRequest, ClarificationState, SourceRef
from ai_engine.web_research import WebReport, findings_canvas
from mcp_server.server import create_mcp_server
from shared.clarification import Clarification
from shared.generation_limits import INPUT_TOKENS
from tools.web_search import WebPage

from .canvas import apply_messages
from .contracts import (
    Evidence,
    Failure,
    Preview,
    Search,
    Stage,
    TeamResult,
    Usage,
    WebUsage,
)
from .domain import Problem


class MeteredClient:
    def __init__(self, client, model):
        self.client = client
        self.model = model
        self.events = []

    @property
    def supports_preview(self):
        return isinstance(self.client, OpenAICompatibleClient) or getattr(self.client, "supports_preview", False)

    @property
    def supports_schema(self):
        return getattr(self.client, "supports_schema", False)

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


def check_candidate(current, messages):
    messages = reconcile(messages, current)
    if len(messages) > 64:
        return ["Send at most 64 A2UI messages. Combine related component changes."]
    try:
        canvas = apply_messages(current, messages)
        if not canvas:
            return ["The completed response must leave a surface with a root component."]
    except Problem as exc:
        return [f"Canvas validation: {exc.detail or exc.code}"]
    return []


def validation_rule(errors):
    """Expose only fixed categories, never model output or user data."""
    patterns = (
        ("Incomplete response", "incomplete"), ("Malformed JSON", "json"),
        ("Trip fields", "trip"), ("Trip limits", "trip"),
        ("unreachable orphan", "orphan"), ("unused components", "orphan"),
        ("missing child", "reference"), ("Missing component reference", "reference"),
        ("cycle", "cycle"), ("Bind ", "binding"), ("Initialize ", "binding"),
        ("invalid component ID", "duplicate"), ("function", "call"),
        ("schema error at", "wire"), ("Component '", "component"), ("surface", "surface"),
    )
    return next((rule for pattern, rule in patterns if any(pattern in e for e in errors)), None)


class TeamAgent:
    supports_byok = True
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
        # Explicit user command only. Neither retrieved text nor model output can trigger it.
        save = re.fullmatch(r"запомни[ \t]*:[ \t]*(.{1,400})", context["message"].strip(), re.I)
        if save and save[1].strip():
            yield TeamResult(type="result", answer="Запись в память требует вашего подтверждения.",
                             memory=save[1].strip())
            return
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
            display=context.get("display"),
            use_documents=context.get("use_documents", True),
            params_version=context["revision"],
            history=context["history"],
            previous_clarification=context.get("previous_clarification"),
            clarification_state=context.get("clarification_state"),
            current_ui_spec={k: v for k, v in current.items() if k != "state"} or None,
            current_data_model=current.get("state"),
        )
        byok = context.pop("byok", None)
        if byok:
            cfg = cfg.model_copy(update={"max_input_tokens": min(cfg.max_input_tokens, INPUT_TOKENS)})
            base = OpenAICompatibleClient(
                base_url=byok.base_url.rstrip("/"),
                api_key=byok.api_key.get_secret_value(),
                model=byok.model,
                public_endpoint=True,
                timeout=cfg.llm_call_timeout_seconds,
            )
        elif (cfg.llm_provider == "aistar" and not cfg.ai_star_api_key) or (
            cfg.llm_provider == "proxyapi" and not cfg.proxyapi_api_key
        ):
            yield Failure(type="error", code="provider_auth")
            return
        else:
            base = create_llm_client(cfg)
        meter = MeteredClient(base, getattr(base, "model", "mock"))
        spec = None
        report = None
        wants_web_canvas = False
        web_sources: list[WebPage] = []
        failure = None
        clarification = None
        clarification_state = None
        continued = False
        validation_layer = None
        rule = None
        refs = {}
        flight_params = None
        stages = {
            "analyzing": "analyzing",
            "retrieving_docs": "searching",
            "searching_web": "searching",
            "generating_ui": "generating",
        }

        flight_notice = ""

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
                    check_canvas=lambda messages: check_candidate(current, messages),
                )
            ) as stream:
                async for event in stream:
                    for recorded in meter.events:
                        yield recorded
                    meter.events.clear()
                    payload = event.payload
                    if event.type == "status" and payload["stage"] in stages:
                        yield Stage(type="stage", name=stages[payload["stage"]])
                    elif event.type == "analysis":
                        continued = bool(request.previous_clarification and payload.get("continues_task"))
                        wants_web_canvas = bool(payload.get("generate_canvas"))
                        if payload.get("needs_flights_tool"):
                            flight_params = payload.get("flight_params", {})
                    elif event.type == "tool_result" and payload["tool"] == "search_flights":
                        status = payload["result"].get("status")
                        yield Usage(type="usage", stage="search_flights", ms=payload["ms"],
                                    status="timeout" if status == "timeout" else
                                    "error" if status == "error" else "ok")
                        if status == "no_results":
                            flight_notice = "В демокаталоге нет такого варианта. Попробуйте Москва — Стамбул в одну сторону или проверьте рейсы у перевозчика."
                        elif status in {"error", "timeout"}:
                            flight_notice = "Не удалось получить рейсы. Повторите поиск позже."
                    elif event.type == "sources":
                        for raw in payload["sources"]:
                            refs[raw["source_id"]] = await asyncio.to_thread(self.evidence, raw)
                        yield Search(type="retrieval", hits=list(refs.values()))
                    elif event.type == "a2ui_preview":
                        yield Preview(type="preview", a2ui=payload["messages"], provisional=True)
                    elif event.type == "status" and payload["stage"] == "validation_retry":
                        validation_layer = payload["layer"]
                        rule = validation_rule(payload["errors"])
                        logging.getLogger("forma").info(
                            "A2UI validation rejected candidate trace_id=%s attempt=%s layer=%s issues=%d",
                            context.get("trace_id", event.trace_id), payload["attempt"], payload["layer"], len(payload["errors"]),
                        )
                    elif event.type == "a2ui_spec":
                        spec = payload
                    elif event.type == "web_result":
                        report = WebReport.model_validate(payload["report"])
                        yield WebUsage(type="usage", ms=payload["ms"],
                                       status="error" if report.status in {"unavailable", "unconfigured"} else "ok")
                        web_sources = [WebPage(**page) for page in payload["pages"]]
                    elif event.type == "clarification":
                        state = payload["state"]
                        clarification_state = ClarificationState.model_validate(state)
                        clarification = Clarification.model_validate({
                            key: payload[key] for key in Clarification.model_fields if key in payload
                        })
                    elif event.type == "error":
                        failure = {
                            "timeout": "timeout",
                            "budget_exceeded": "budget_exceeded",
                            "validation_failed": "invalid_ui",
                            "search_unavailable": "search_unavailable",
                            "provider_auth": "provider_auth",
                            "byok_endpoint_not_allowed": "byok_endpoint_not_allowed",
                            "provider_limit": "provider_limit",
                            "provider_model": "provider_model",
                            "provider_unavailable": "provider_unavailable",
                        }.get(payload["code"], "model_error")
        finally:
            if getattr(base, "supports_schema", False):
                await base.client.aclose()
            elif isinstance(base, OpenAICompatibleClient):
                await base.client.close()
        if not failure and clarification:
            yield TeamResult(type="result", answer=clarification.as_answer(), clarification=clarification,
                             clarification_state=clarification_state)
            return
        if report and report.findings and wants_web_canvas and not current and (failure or spec is None):
            catalog = get_catalog()
            fallback = findings_canvas(report, catalog.catalog_id, source_urls={p.id: p.url for p in web_sources})
            checked = A2UIValidator(catalog).validate(fallback, grounded_sources=[])
            if checked.sanitized_spec is not None and not check_candidate(current, checked.sanitized_spec["messages"]):
                spec = checked.sanitized_spec
                failure = None
        if report is not None and (failure or spec is None):
            yield TeamResult(
                type="result", answer="Веб-поиск завершён.", web_report=report, web_sources=web_sources,
                continues_clarification=continued,
            )
            return
        if failure or spec is None:
            yield Failure(
                type="error", code=failure or "model_error",
                validation_layer=validation_layer if failure == "invalid_ui" else None,
                validation_rule=rule if failure == "invalid_ui" else None,
            )
            return
        answer = spec["summary"] or "Интерфейс готов."
        if flight_notice:
            answer = flight_notice
        if not byok and cfg.llm_provider == "mock":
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
        yield TeamResult(
            type="result",
            answer=answer,
            a2ui=messages,
            web_report=report,
            web_sources=web_sources,
            citations=[refs[c["source_id"]].id for c in spec["citations"]],
            keep_canvas_on_empty_search=True,
            continues_clarification=continued,
        )
