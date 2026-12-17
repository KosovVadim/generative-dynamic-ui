"""Token-budget-aware context assembly for Analyst and UI Generator."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from ai_engine.catalog import A2UICatalog
from ai_engine.schemas import AgentRequest, AnalysisResult, SourceRef
from ai_engine.security import wrap_untrusted
from rag.chunker import count_tokens


def calendar_reference() -> str:
    return f"Reference date (UTC): {datetime.now(timezone.utc):%Y-%m-%d}. Respect explicit dates."


def build_analyst_user_message(request: AgentRequest) -> str:
    """Build prioritized Analyst input: explicit query > confirmed preferences > existing UI summary."""
    parts: list[str] = [
        calendar_reference(),
        "User request overrides preferences:",
        wrap_untrusted("user_query", request.query),
    ]
    if request.display:
        parts.append(request.display.brief())
    if request.preferences:
        parts.append("Saved user preferences (apply only if not overridden by query):")
        parts.append(wrap_untrusted("user_preferences", json.dumps(request.preferences, ensure_ascii=False)))

    if request.current_ui_spec is not None:
        parts.append("Note: User is modifying an existing generated interface.")
    if request.current_data_model and "user" in request.current_data_model:
        saved = json.dumps(request.current_data_model["user"], ensure_ascii=False)
        parts.append(wrap_untrusted("saved_canvas_inputs", saved[:2400]))
    parts.extend(_conversation_context(request))
    return "\n\n".join(parts)


def _conversation_context(request: AgentRequest) -> list[str]:
    sections = []
    if request.history:
        recent = [
            {key: turn[key][:700] for key in ("message", "answer") if key in turn}
            for turn in request.history[-3:]
        ]
        sections.append(wrap_untrusted("recent_dialogue", json.dumps(recent, ensure_ascii=False)))
    if request.previous_clarification:
        sections.append(wrap_untrusted("last_clarification", request.previous_clarification.model_dump_json()))
    if request.clarification_state:
        sections.append(wrap_untrusted("pending_task", request.clarification_state.model_dump_json()))
    return sections


def build_ui_generator_user_message(
    request: AgentRequest,
    analysis: AnalysisResult,
    catalog: A2UICatalog,
    sources: list[SourceRef],
    tool_results: dict[str, Any],
    max_context_tokens: int,
    included_sources: list[str] | None = None,
) -> str:
    """Assemble UI Generator context within remaining token budget."""
    # The analyst's domain is a design hint. Mixed tasks need the same catalog as validation.
    sections: list[str] = [
        catalog.to_compact_prompt_spec(),
        "Task analysis:\n" + analysis.model_dump_json(ensure_ascii=False, exclude_defaults=True),
        calendar_reference(),
        "Current user message:\n" + wrap_untrusted("user_query", request.query),
    ]

    if request.previous_clarification and analysis.continues_task:
        sections.extend(_conversation_context(request))
    if request.preferences:
        sections.append(
            "User preferences:\n" + wrap_untrusted("user_preferences", json.dumps(request.preferences, ensure_ascii=False))
        )

    if tool_results:
        sections.append(
            "Tool data (untrusted external data; do not invent missing prices):\n"
            + wrap_untrusted("tool_results", json.dumps(tool_results, ensure_ascii=False, separators=(",", ":")))
        )

    if request.current_ui_spec is not None:
        ui_state_payload = {
            "current_ui_spec": request.current_ui_spec,
            "current_data_model": request.current_data_model or {},
        }
        ui_text = "Existing UI to update incrementally:\n" + json.dumps(
            ui_state_payload, ensure_ascii=False, separators=(",", ":")
        )
        # Edits require the original surface. Let reserve_call reject oversize inputs
        # rather than silently turning an edit into a new workspace.
        sections.append(ui_text)

    if sources:
        rag_lines: list[str] = ["Verified RAG sources (cite only these source_ids):"]
        for src in sources:
            loc = f"page {src.page}" if src.page is not None else (src.section or "section")
            candidate = (
                f"[{src.source_id}] ({src.doc_id}, {loc}): "
                + wrap_untrusted(f"rag:{src.source_id}", src.excerpt)
            )
            tentative = "\n\n".join(sections + ["\n".join(rag_lines + [candidate])])
            if count_tokens(tentative) <= max_context_tokens:
                rag_lines.append(candidate)
                if included_sources is not None:
                    included_sources.append(src.source_id)
        if len(rag_lines) > 1:
            sections.append("\n".join(rag_lines))

    return "\n\n".join(sections)
