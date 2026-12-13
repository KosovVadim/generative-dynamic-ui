"""Bounded asynchronous Agent Loop orchestrating Analyst, MCP RAG, tools, UI Generator, and A2UIValidator."""

from __future__ import annotations

import asyncio
from pathlib import Path
from collections.abc import Awaitable, Callable
from typing import Any, AsyncIterator
from uuid import uuid4

from openai import APIError

from ai_engine.a2ui_validator import A2UIValidator
from ai_engine.analyst import run_analyst
from ai_engine.catalog import A2UICatalog, get_catalog
from ai_engine.config import AISettings, get_settings
from ai_engine.event_plan import event_task
from ai_engine.flight_surface import demo_flight_surface
from ai_engine.llm_client import BaseLLMClient, create_llm_client
from ai_engine.schemas import AgentEvent, AgentRequest, SourceRef
from ai_engine.security import sanitize_text, scan_prompt_injection
from ai_engine.token_budget import BudgetExceededError, TokenBudgetManager
from ai_engine.ui_generator import run_ui_generator
from rag.retriever import LocalVectorRetriever, VectorRetriever
from tools.registry import run_flight_search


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

    async def _run_cancellable(coro: Any) -> Any:
        if cancel_event is None:
            return await coro
        if cancel_event.is_set():
            if hasattr(coro, "close"):
                coro.close()
            raise asyncio.CancelledError()
        work_task = asyncio.create_task(coro)
        cancel_task = asyncio.create_task(cancel_event.wait())
        try:
            done, _ = await asyncio.wait({work_task, cancel_task}, return_when=asyncio.FIRST_COMPLETED)
            if cancel_task in done and not work_task.done():
                work_task.cancel()
                await asyncio.gather(work_task, return_exceptions=True)
                raise asyncio.CancelledError()
            return await work_task
        finally:
            if not cancel_task.done():
                cancel_task.cancel()
                await asyncio.gather(cancel_task, return_exceptions=True)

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
            analysis = await _run_cancellable(run_analyst(request=request, llm_client=client, budget=budget))
            yield AgentEvent(trace_id=trace_id, type="analysis", payload=analysis.model_dump())

            if _is_cancelled():
                yield AgentEvent(trace_id=trace_id, type="error", payload={"code": "cancelled", "message": "Cancelled"})
                return

            clarification = analysis.clarification
            previous = request.previous_clarification
            if clarification and analysis.missing_fields:
                plan = sanitize_text(clarification.plan).strip()
                question = sanitize_text(clarification.question).strip()
                same_question = (
                    analysis.continues_task
                    and previous is not None
                    and question.casefold().rstrip("?") == previous.question.casefold().rstrip("?")
                )
                if plan and question and not same_question:
                    yield AgentEvent(
                        trace_id=trace_id, type="clarification", payload={"plan": plan, "question": question}
                    )
                    yield AgentEvent(trace_id=trace_id, type="usage", payload=budget.usage.model_dump())
                    yield AgentEvent(trace_id=trace_id, type="done", payload={"trace_id": trace_id})
                    return

            # Step 2: Bounded tool calls (RAG via MCP/retriever + optional flights)
            sources: list[SourceRef] = []
            tool_results: dict[str, Any] = {}
            steps_used = 0

            if analysis.rag_queries and steps_used < cfg.max_agent_steps:
                steps_used += 1
                yield AgentEvent(trace_id=trace_id, type="status", payload={"stage": "retrieving_docs"})
                query_text = analysis.rag_queries[0]
                if search_docs is None:
                    rag_retriever = retriever or _default_retriever(cfg)
                    sources = rag_retriever.search(query_text, top_k=cfg.rag_top_k)
                else:
                    try:
                        async with asyncio.timeout(cfg.mcp_call_timeout_seconds):
                            sources = await search_docs(query_text, cfg.rag_top_k)
                    except Exception:
                        yield AgentEvent(trace_id=trace_id, type="error", payload={"code":"search_unavailable"})
                        return
                yield AgentEvent(
                    trace_id=trace_id,
                    type="sources",
                    payload={"sources": [s.model_dump() for s in sources]},
                )

            if analysis.needs_flights_tool and steps_used < cfg.max_agent_steps:
                steps_used += 1
                yield AgentEvent(trace_id=trace_id, type="status", payload={"stage": "calling_flights_tool"})
                flight_args = dict(analysis.flight_params)
                flight_args["params_version"] = request.params_version
                flight_res = await run_flight_search(flight_args, timeout_seconds=cfg.mcp_call_timeout_seconds)
                tool_results["search_flights"] = flight_res
                yield AgentEvent(trace_id=trace_id, type="tool_result", payload={"tool": "search_flights", "result": flight_res})

            if _is_cancelled():
                yield AgentEvent(trace_id=trace_id, type="error", payload={"code": "cancelled", "message": "Cancelled"})
                return

            # Step 3: UI Generator + A2UI Validation (max 1 retry within budget)
            yield AgentEvent(trace_id=trace_id, type="status", payload={"stage": "generating_ui"})
            final_validation = None
            structured_event = event_task(request, analysis, ui_catalog) is not None
            flight_view = None
            if not request.current_ui_spec and "search_flights" in tool_results:
                flight_view = demo_flight_surface(tool_results["search_flights"], analysis, ui_catalog)
            if flight_view and request.previous_clarification and analysis.continues_task:
                final_validation = validator.validate(flight_view, grounded_sources=sources)
            using_flight_view = final_validation is not None and final_validation.valid

            for attempt in range(0 if using_flight_view else 2):
                final_validation = None
                stream_preview = (
                    attempt == 0 and not request.current_ui_spec
                    and not analysis.needs_flights_tool and getattr(client, "supports_preview", False) is True
                    and not structured_event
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
                        on_message=queue.put_nowait if stream_preview else None,
                    )
                    if stream_preview:
                        task = asyncio.create_task(generation)
                        task.add_done_callback(lambda _: queue.put_nowait(None))
                        try:
                            message = await queue.get()
                            if message and "createSurface" in message:
                                preview = validator.validate({"messages": [message]}, grounded_sources=sources)
                                if preview.valid and preview.sanitized_spec is not None:
                                    yield AgentEvent(trace_id=trace_id, type="a2ui_preview", payload=preview.sanitized_spec)
                            raw_ui = await task
                        finally:
                            if not task.done():
                                task.cancel()
                            await asyncio.gather(task, return_exceptions=True)
                    else:
                        raw_ui = await _run_cancellable(generation)
                except ValueError as exc:
                    validation_feedback = [str(exc)]
                    yield AgentEvent(
                        trace_id=trace_id,
                        type="status",
                        payload={"stage": "validation_retry", "attempt": attempt + 1, "errors": validation_feedback},
                    )
                    if budget.remaining_calls() <= 0:
                        final_validation = None
                        break
                    continue

                yield AgentEvent(trace_id=trace_id, type="status", payload={"stage": "validating_ui", "attempt": attempt + 1})
                current = request.current_ui_spec or {}
                starts_with_create = any("createSurface" in msg for msg in raw_ui.get("messages", []) if isinstance(msg, dict))
                existing = {current["surfaceId"]} if current.get("surfaceId") and not starts_with_create else set()
                raw_comps = current.get("components")
                existing_comps: dict[str, dict[str, Any]] | None = None
                if existing and isinstance(raw_comps, dict):
                    existing_comps = raw_comps
                elif existing and isinstance(raw_comps, list):
                    existing_comps = {c["id"]: c for c in raw_comps if isinstance(c, dict) and isinstance(c.get("id"), str)}
                final_validation = validator.validate(
                    raw_ui,
                    grounded_sources=sources,
                    existing_surfaces=existing,
                    existing_components=existing_comps,
                    existing_data_model=request.current_data_model if existing else None,
                )
                if final_validation.valid:
                    break
                validation_feedback = final_validation.errors
                yield AgentEvent(
                    trace_id=trace_id,
                    type="status",
                    payload={"stage": "validation_retry", "attempt": attempt + 1, "errors": validation_feedback},
                )
                if budget.remaining_calls() <= 0:
                    break

            if flight_view and (final_validation is None or not final_validation.valid):
                final_validation = validator.validate(flight_view, grounded_sources=sources)
                using_flight_view = True

            if final_validation is None or not final_validation.valid or final_validation.sanitized_spec is None:
                err_list = (
                    final_validation.errors
                    if final_validation is not None
                    else (validation_feedback or ["Unknown validation error"])
                )
                reason = "output_truncated" if any("finish_reason=length" in e for e in err_list) else "schema_validation"
                yield AgentEvent(
                    trace_id=trace_id,
                    type="error",
                    payload={
                        "code": "validation_failed",
                        "reason": reason,
                        "errors": err_list,
                    },
                )
            else:
                # Attach flight tool rows as an A2UI 1.0 updateDataModel message when flights were fetched
                spec = final_validation.sanitized_spec
                if (
                    not using_flight_view
                    and "search_flights" in tool_results
                    and tool_results["search_flights"].get("status") == "ok"
                ):
                    offers = []
                    for opt in tool_results["search_flights"].get("options", []):
                        price_str = f"{opt['price']} {opt['currency']}" if opt.get("price") is not None else "тариф уточняется"
                        offers.append({
                            **opt,
                            "title": f"[ДЕМО] {opt['airline']} · {opt['origin']} — {opt['destination']} · {price_str}",
                        })
                    messages = list(spec.get("messages", []))
                    current = request.current_ui_spec or {}
                    surface_id = current.get("surfaceId") or "flights"
                    for m in messages:
                        for op in ("createSurface", "updateComponents", "updateDataModel"):
                            if op in m and isinstance(m[op], dict) and m[op].get("surfaceId"):
                                surface_id = m[op]["surfaceId"]
                                break
                        else:
                            continue
                        break
                    messages.append({
                        "version": "1.0",
                        "updateDataModel": {
                            "surfaceId": surface_id,
                            "path": "/server/offers",
                            "value": offers,
                        },
                    })
                    starts_with_create = any("createSurface" in m for m in messages if isinstance(m, dict))
                    existing = {current["surfaceId"]} if current.get("surfaceId") and not starts_with_create else set()
                    raw_comps = current.get("components")
                    existing_comps = (
                        raw_comps
                        if isinstance(raw_comps, dict)
                        else (
                            {c["id"]: c for c in raw_comps if isinstance(c, dict) and isinstance(c.get("id"), str)}
                            if isinstance(raw_comps, list)
                            else None
                        )
                    )
                    recheck = validator.validate(
                        {"summary": spec["summary"], "citations": spec["citations"], "messages": messages},
                        grounded_sources=sources,
                        existing_surfaces=existing if existing else None,
                        existing_components=existing_comps if existing else None,
                        existing_data_model=request.current_data_model if existing else None,
                    )
                    if not recheck.valid or recheck.sanitized_spec is None:
                        yield AgentEvent(
                            trace_id=trace_id,
                            type="error",
                            payload={"code": "validation_failed", "reason": "post_tool_merge", "errors": recheck.errors},
                        )
                        return
                    spec = recheck.sanitized_spec

                yield AgentEvent(
                    trace_id=trace_id,
                    type="a2ui_spec",
                    payload={
                        **spec,
                        "warnings": final_validation.warnings,
                    },
                )

    except asyncio.CancelledError:
        yield AgentEvent(trace_id=trace_id, type="error", payload={"code": "cancelled", "message": "Cancelled"})
    except BudgetExceededError as exc:
        msg_str = str(exc)
        reason = "calls" if "call limit" in msg_str else ("input_tokens" if "Input token" in msg_str else "output_tokens")
        err_payload: dict[str, Any] = {"code": "budget_exceeded", "reason": reason, "message": msg_str}
        if validation_feedback:
            err_payload["previous_errors"] = validation_feedback
        yield AgentEvent(trace_id=trace_id, type="error", payload=err_payload)
    except asyncio.TimeoutError:
        yield AgentEvent(trace_id=trace_id, type="error", payload={"code": "timeout", "message": "Generation timed out."})
    except APIError as exc:
        yield AgentEvent(trace_id=trace_id, type="error", payload={"code": "model_unavailable", "message": type(exc).__name__})
    except Exception as exc:
        yield AgentEvent(trace_id=trace_id, type="error", payload={"code": "internal_error", "message": type(exc).__name__})
    yield AgentEvent(trace_id=trace_id, type="usage", payload=budget.usage.model_dump())
    yield AgentEvent(trace_id=trace_id, type="done", payload={"trace_id": trace_id})
