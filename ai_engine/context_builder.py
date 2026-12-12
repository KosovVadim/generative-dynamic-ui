"""Token-budget-aware context assembly for Analyst and UI Generator."""

from __future__ import annotations

import json
import re
from typing import Any

from ai_engine.catalog import A2UICatalog, COMPOSITION_COMPONENTS
from ai_engine.schemas import AgentRequest, AnalysisResult, SourceRef
from ai_engine.security import wrap_untrusted
from rag.chunker import count_tokens


# Only the prompt view is narrowed; validation still uses the normal MVP catalog.
_BASE = {"Layout", "Typography", "Column", "Row", "Text", "Button", "Conditional", "Badge"}
_DOMAIN_COMPONENTS = (
    ({"travel", "trip", "itinerary", "route"}, {*COMPOSITION_COMPONENTS, "List", "Table", "Timeline", "NumberInput", "DateTimeInput", "SortableList", "EditableDataGrid", "Select", "Map"}),
    ({"flights", "flight"}, {"List", "Table", "Select", "CheckBox", "DateTimeInput", "RangeSlider", "NumberInput"}),
    ({"workload", "assignment", "team", "kanban"}, {"Kanban", "List", "SortableList", "Select", "Table", "EditableDataGrid", "ProgressBar"}),
    ({"practice", "education", "quiz", "learning", "math", "exercise"}, {"NumberInput", "TextField", "ChoicePicker", "Stepper", "Flashcard", "ProgressBar", "Timer"}),
    ({"comparison", "compare", "diff"}, {"Table", "List", "Card", "Select", "SearchInput", "SortableList", "BarChart"}),
)


def _prompt_components(domain: str, editing: bool) -> set[str] | None:
    if editing:
        return None
    labels = set(re.findall(r"[a-z]+", domain.casefold()))
    matches = [components for keys, components in _DOMAIN_COMPONENTS if labels & keys]
    if not matches:
        return None
    return _BASE.union(*matches)


def build_analyst_user_message(request: AgentRequest) -> str:
    """Build prioritized Analyst input: explicit query > confirmed preferences > existing UI summary."""
    parts: list[str] = [
        "User request (explicit request always takes priority over saved preferences):",
        wrap_untrusted("user_query", request.query),
    ]
    if request.preferences:
        parts.append("Saved user preferences (apply only if not overridden by query):")
        parts.append(wrap_untrusted("user_preferences", json.dumps(request.preferences, ensure_ascii=False)))

    if request.current_ui_spec is not None:
        parts.append("Note: User is modifying an existing generated interface.")
    if request.history:
        recent=[{k:v[:250] for k,v in turn.items()} for turn in request.history[-3:]]
        parts.append(wrap_untrusted("recent_dialogue",json.dumps(recent,ensure_ascii=False)))
    return "\n\n".join(parts)


def build_ui_generator_user_message(
    request: AgentRequest,
    analysis: AnalysisResult,
    catalog: A2UICatalog,
    sources: list[SourceRef],
    tool_results: dict[str, Any],
    max_context_tokens: int,
) -> str:
    """Assemble UI Generator context within remaining token budget."""
    components = _prompt_components(analysis.domain, request.current_ui_spec is not None)
    catalog_text = (
        catalog.to_compact_prompt_spec()
        if components is None else catalog.to_compact_prompt_spec(component_names=components)
    )
    sections: list[str] = [
        catalog_text,
        "Task analysis:\n" + analysis.model_dump_json(ensure_ascii=False, exclude_defaults=True),
        "Original user request:\n" + wrap_untrusted("user_query", request.query),
    ]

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
        if len(rag_lines) > 1:
            sections.append("\n".join(rag_lines))

    return "\n\n".join(sections)
