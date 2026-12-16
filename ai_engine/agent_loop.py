"""Bounded asynchronous Agent Loop orchestrating Analyst, MCP RAG, tools, UI Generator, and A2UIValidator."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
from openai import APIConnectionError, APIStatusError, APITimeoutError

from ai_engine.a2ui_validator import A2UIValidator
from ai_engine.analyst import run_analyst
from ai_engine.surface_repair import prepare_new_surface, remove_unused_labels
from ai_engine.byok_transport import UnsafeModelEndpoint
from ai_engine.catalog import A2UICatalog, get_catalog
from ai_engine.clarification import clarification_for, continue_analysis
from ai_engine.config import AISettings, get_settings
from ai_engine.llm_client import BaseLLMClient, create_llm_client
from ai_engine.schemas import AgentEvent, AgentRequest, SourceRef, ValidationResult
from ai_engine.security import scan_prompt_injection
from ai_engine.token_budget import BudgetExceededError, TokenBudgetManager
from ai_engine.ui_generator import RejectedProgram, run_ui_generator
from ai_engine.web_research import plan_search_queries, report_payload, verify_findings, zero_budget
from rag.retriever import LocalVectorRetriever, VectorRetriever
from tools.registry import run_flight_search
from tools.web_search import merge_searches, search_web


def _default_retriever(settings: AISettings) -> LocalVectorRetriever:
    retriever = LocalVectorRetriever(Path(settings.rag_index_path))
    if not retriever.chunks and Path(settings.rag_docs_dir).exists():
        retriever.build_from_dir(
            Path(settings.rag_docs_dir),
            chunk_tokens=settings.rag_chunk_tokens,
            overlap_tokens=settings.rag_chunk_overlap,
        )
    return retriever


async def run_agent_loop(
    request: AgentRequest,
    settings: AISettings | None = None,
    llm_client: BaseLLMClient | None = None,
    retriever: VectorRetriever | None = None,
    catalog: A2UICatalog | None = None,
    cancel_event: asyncio.Event | None = None,
    search_docs: Callable[[str, int], Awaitable[list[SourceRef]]] | None = None,
    check_canvas: Callable[[list[dict[str, Any]]], list[str]] | None = None,
) -> AsyncIterator[AgentEvent]:
    """Execute the bounded Agent Loop and stream validated AgentEvent objects."""
    cfg = settings or get_settings()
    client = llm_client or create_llm_client(cfg)
    ui_catalog = catalog or get_catalog()
    validator = A2UIValidator(ui_catalog)
    budget = TokenBudgetManager(
        max_calls=cfg.max_llm_calls,
        max_input_tokens=cfg.max_input_tokens,
        max_output_tokens=cfg.max_output_tokens,
    )
    trace_id = uuid4().hex[:12]

    def _is_cancelled() -> bool:
        return cancel_event is not None and cancel_event.is_set()

    # Audit incoming query for prompt injection patterns (without blocking normal queries)
    injection_flags = scan_prompt_injection(request.query)
    if injection_flags:
        yield AgentEvent(
            trace_id=trace_id,
            type="status",
            payload={"stage": "security_audit", "injection_flags": injection_flags},
        )

    validation_feedback: list[str] | None = None
    try:
        async with asyncio.timeout(cfg.request_timeout_seconds):
            if _is_cancelled():
                yield AgentEvent(trace_id=trace_id, type="error", payload={"code": "cancelled", "message": "Cancelled"})
                return

            # Step 1: Analyst
            yield AgentEvent(trace_id=trace_id, type="status", payload={"stage": "analyzing"})
            analysis = continue_analysis(request, await run_analyst(request=request, llm_client=client, budget=budget))
            yield AgentEvent(trace_id=trace_id, type="analysis", payload=analysis.model_dump())

            if _is_cancelled():
                yield AgentEvent(trace_id=trace_id, type="error", payload={"code": "cancelled", "message": "Cancelled"})
                return

            if analysis.missing_fields or (analysis.clarification and not analysis.continues_task):
                clarification, state = clarification_for(request, analysis)
                yield AgentEvent(
                    trace_id=trace_id, type="clarification",
                    payload={**clarification.model_dump(), "state": state.model_dump()},
                )
                yield AgentEvent(trace_id=trace_id, type="usage", payload=budget.usage.model_dump())
                yield AgentEvent(trace_id=trace_id, type="done", payload={"trace_id": trace_id})
                return

            tool_results: dict[str, Any] = {}
            web_query = analysis.web_query.strip()
            active_goal = (
                request.clarification_state.goal
                if request.clarification_state and analysis.continues_task
                else request.query
            )
            if web_query and cfg.max_agent_steps > 0:
                yield AgentEvent(trace_id=trace_id, type="status", payload={"stage": "searching_web"})
                started = time.monotonic()
                if analysis.generate_canvas and cfg.max_agent_steps > 1:
                    primary, alternate = plan_search_queries(web_query, analysis, active_goal)
                    first, second = await asyncio.gather(search_web(primary, cfg), search_web(alternate, cfg))
                    search = merge_searches(first, second)
                    if search.status == "unavailable" and not _is_cancelled():
                        search = await search_web(alternate, cfg)
                else:
                    search = await search_web(web_query, cfg)
                elapsed = round((time.monotonic() - started) * 1000)
                if _is_cancelled():
                    yield AgentEvent(trace_id=trace_id, type="error", payload={"code": "cancelled"})
                    return
                report = await verify_findings(search, analysis, client, budget, active_goal)
                yield AgentEvent(trace_id=trace_id, type="web_result", payload={
                    **report_payload(report, search), "ms": elapsed,
                })
                if not analysis.generate_canvas or (not report.findings and zero_budget(analysis)):
                    yield AgentEvent(trace_id=trace_id, type="usage", payload=budget.usage.model_dump())
                    yield AgentEvent(trace_id=trace_id, type="done", payload={"trace_id": trace_id})
                    return
                tool_results["web_search"] = {
                    "status": report.status,
                    "verified_findings": [row.model_dump(exclude_none=True) for row in report.findings],
                    "unverified_links": list(report.unverified_links),
                    "source_urls": {page.id: page.url for page in search.pages},
                }

            # Step 2: Bounded tool calls (RAG via MCP/retriever + optional flights)
            sources: list[SourceRef] = []
            used_web = "web_search" in tool_results
            docs = request.use_documents and not used_web and bool(analysis.rag_queries) and cfg.max_agent_steps > 0
            flights = analysis.needs_flights_tool and cfg.max_agent_steps > int(docs)
            if docs:
                yield AgentEvent(trace_id=trace_id, type="status", payload={"stage": "retrieving_docs"})
            if flights:
                yield AgentEvent(trace_id=trace_id, type="status", payload={"stage": "calling_flights_tool"})

            # These are independent read operations. Keep emission order stable and
            # own the task until completion even if the consumer closes the stream.
            flight_task = None
            if flights:
                flight_args = dict(analysis.flight_params, params_version=request.params_version)

                async def timed_search():
                    start = time.monotonic()
                    result = await run_flight_search(flight_args, timeout_seconds=cfg.mcp_call_timeout_seconds)
                    return result, round((time.monotonic() - start) * 1000)

                flight_task = asyncio.create_task(timed_search())
            try:
                if docs:
                    query_text = analysis.rag_queries[0]
                    if search_docs is None:
                        rag_retriever = retriever or _default_retriever(cfg)
                        sources = await asyncio.to_thread(rag_retriever.search, query_text, top_k=cfg.rag_top_k)
                    else:
                        try:
                            async with asyncio.timeout(cfg.mcp_call_timeout_seconds):
                                sources = await search_docs(query_text, cfg.rag_top_k)
                        except Exception:
                            yield AgentEvent(trace_id=trace_id, type="error", payload={"code":"search_unavailable"})
                            return
                    yield AgentEvent(trace_id=trace_id, type="sources",
                                     payload={"sources": [s.model_dump() for s in sources]})
                if flight_task:
                    flight_res, flight_ms = await flight_task
                    tool_results["search_flights"] = flight_res
                    yield AgentEvent(trace_id=trace_id, type="tool_result",
                                     payload={"tool": "search_flights", "result": flight_res,
                                              "ms": flight_ms})
            finally:
                if flight_task and not flight_task.done():
                    flight_task.cancel()
                if flight_task:
                    await asyncio.gather(flight_task, return_exceptions=True)

            if _is_cancelled():
                yield AgentEvent(trace_id=trace_id, type="error", payload={"code": "cancelled", "message": "Cancelled"})
                return

            # Step 3: UI Generator + A2UI Validation (max 1 retry within budget)
            yield AgentEvent(trace_id=trace_id, type="status", payload={"stage": "generating_ui"})
            final_validation = None

            rejected_messages = None
            rejected_source = None
            for attempt in range(1 if used_web else 2):
                final_validation = None
                stream_preview = (
                    attempt == 0 and not request.current_ui_spec and not used_web
                    and not analysis.needs_flights_tool and getattr(client, "supports_preview", False) is True
                )
                queue: asyncio.Queue = asyncio.Queue()
                try:
                    generation = run_ui_generator(
                        request=request,
                        analysis=analysis,
                        catalog=ui_catalog,
                        sources=sources,
                        tool_results=tool_results,
                        llm_client=client,
                        budget=budget,
                        validation_feedback=validation_feedback,
                        rejected_messages=rejected_messages,
                        rejected_source=rejected_source,
                        on_message=queue.put_nowait if stream_preview else None,
                    )
                    if stream_preview:
                        task = asyncio.create_task(generation)
                        task.add_done_callback(lambda _: queue.put_nowait(None))
                        try:
                            while (message := await queue.get()) is not None:
                                if "createSurface" in message:
                                    preview = await asyncio.to_thread(validator.validate, {"messages": [message]}, grounded_sources=sources)
                                    if preview.valid and preview.sanitized_spec is not None:
                                        yield AgentEvent(trace_id=trace_id, type="a2ui_preview", payload=preview.sanitized_spec)
                            raw_ui = await task
                        finally:
                            if not task.done():
                                task.cancel()
                            await asyncio.gather(task, return_exceptions=True)
                    else:
                        raw_ui = await generation
                except BudgetExceededError:
                    if not attempt or not validation_feedback:
                        raise
                    break
                except ValueError as exc:
                    if isinstance(exc, RejectedProgram):
                        rejected_source = exc.source
                    validation_feedback = [
                        str(exc) + " Return one complete compact JSON object with the main result and essential bindings."
                    ]
                    yield AgentEvent(
                        trace_id=trace_id, type="status",
                        payload={"stage": "validation_retry", "layer": "model_json",
                                 "attempt": attempt + 1, "errors": validation_feedback},
                    )
                    if budget.remaining_calls() <= 0:
                        final_validation = None
                        break
                    continue

                yield AgentEvent(trace_id=trace_id, type="status", payload={"stage": "validating_ui", "attempt": attempt + 1})
                current = request.current_ui_spec or {}
                if not current:
                    raw_ui = prepare_new_surface(raw_ui, ui_catalog.catalog_id)
                messages = raw_ui.get("messages") if isinstance(raw_ui, dict) else None
                starts_with_create = isinstance(messages, list) and any(
                    isinstance(message, dict) and "createSurface" in message for message in messages
                )
                existing = {current["surfaceId"]} if current.get("surfaceId") and not starts_with_create else set()
                final_validation = validator.validate(
                    raw_ui, grounded_sources=sources, existing_surfaces=existing, trace_id=trace_id,
                )
                if not current and not final_validation.valid:
                    repaired = remove_unused_labels(raw_ui, final_validation.errors)
                    if repaired is not None:
                        final_validation = validator.validate(repaired, grounded_sources=sources, trace_id=trace_id)
                        if final_validation.valid:
                            final_validation.warnings.append("Removed unused static labels.")
                layer = "schema"
                if final_validation.valid and final_validation.sanitized_spec is not None:
                    errors = check_canvas(final_validation.sanitized_spec["messages"]) if check_canvas else []
                    if not errors:
                        break
                    layer = "canvas"
                    final_validation = ValidationResult(valid=False, errors=errors)
                rejected_messages = messages
                validation_feedback = final_validation.errors
                yield AgentEvent(
                    trace_id=trace_id,
                    type="status",
                    payload={"stage": "validation_retry", "layer": layer, "attempt": attempt + 1, "errors": validation_feedback},
                )
                if budget.remaining_calls() <= 0:
                    break

            if final_validation is None or not final_validation.valid or final_validation.sanitized_spec is None:
                err_list = (
                    final_validation.errors
                    if final_validation is not None
                    else (validation_feedback or ["Unknown validation error"])
                )
                yield AgentEvent(
                    trace_id=trace_id,
                    type="error",
                    payload={
                        "code": "validation_failed",
                        "errors": err_list,
                    },
                )
            else:
                # Attach flight tool rows as an A2UI 1.0 updateDataModel message when flights were fetched
                spec = final_validation.sanitized_spec
                if (
                    "search_flights" in tool_results
                    and tool_results["search_flights"].get("status") == "ok"
                ):
                    offers = []
                    for opt in tool_results["search_flights"].get("options", []):
                        price_str = f"{opt['price']} {opt['currency']}" if opt.get("price") is not None else "тариф уточняется"
                        offers.append({
                            **opt,
                            "title": f"[ДЕМО] {opt['airline']} · {opt['origin']} — {opt['destination']} · {price_str}",
                        })
                    messages = spec.get("messages", [])
                    surface_id = "flights"
                    for m in messages:
                        if "createSurface" in m:
                            surface_id = m["createSurface"].get("surfaceId", "flights")
                            break
                    messages.append({
                        "version": "1.0",
                        "updateDataModel": {
                            "surfaceId": surface_id,
                            "path": "/server/offers",
                            "value": offers,
                        },
                    })

                yield AgentEvent(
                    trace_id=trace_id,
                    type="a2ui_spec",
                    payload={
                        **spec,
                        "warnings": final_validation.warnings,
                    },
                )

    except BudgetExceededError as exc:
        err_payload: dict[str, Any] = {"code": "budget_exceeded", "message": str(exc)}
        if validation_feedback:
            err_payload["previous_errors"] = validation_feedback
        yield AgentEvent(trace_id=trace_id, type="error", payload=err_payload)
    except (APIStatusError, httpx.HTTPStatusError) as exc:
        status = exc.response.status_code
        if status in (401, 403):
            code = "provider_auth"
        elif status in (402, 429):
            code = "provider_limit"
        elif status in (400, 404, 422):
            code = "provider_model"
        else:
            code = "provider_unavailable"
        yield AgentEvent(trace_id=trace_id, type="error", payload={"code": code})
    except (APITimeoutError, httpx.TimeoutException):
        yield AgentEvent(trace_id=trace_id, type="error", payload={"code": "timeout"})
    except (APIConnectionError, httpx.TransportError) as exc:
        code = "byok_endpoint_not_allowed" if isinstance(exc.__cause__, UnsafeModelEndpoint) else "provider_unavailable"
        yield AgentEvent(trace_id=trace_id, type="error", payload={"code": code})
    except asyncio.TimeoutError:
        yield AgentEvent(trace_id=trace_id, type="error", payload={"code": "timeout", "message": "Generation timed out."})
    except Exception as exc:
        yield AgentEvent(trace_id=trace_id, type="error", payload={"code": "internal_error", "message": type(exc).__name__})
    finally:
        if llm_client is None and getattr(client, "supports_schema", False) is True:
            await client.client.aclose()
    yield AgentEvent(trace_id=trace_id, type="usage", payload=budget.usage.model_dump())
    yield AgentEvent(trace_id=trace_id, type="done", payload={"trace_id": trace_id})
