"""UI Generator agent runner."""

from __future__ import annotations

import re
from typing import Any

from ai_engine.catalog import A2UICatalog
from ai_engine.context_builder import build_ui_generator_user_message
from ai_engine.event_plan import EVENT_PLAN_PROMPT, VENUE_PROMPT, build_event_surface, build_venue_surface, event_task
from ai_engine.llm_client import BaseLLMClient, LLMOutputParseError
from ai_engine.prompts.ui_generator import build_ui_system_prompt
from ai_engine.schemas import AgentRequest, AnalysisResult, SourceRef
from ai_engine.token_budget import TokenBudgetManager
from shared.generation_limits import UI_RESPONSE_TOKENS


def _repair_feedback(errors: list[str]) -> str:
    # Identical errors often repeat across every row or metric in a generated surface.
    by_issue: dict[str, int] = {}
    for error in errors:
        issue = re.sub(r"^Component '[^']+' \((\w+)\)", r"\1", error)
        by_issue[issue] = by_issue.get(issue, 0) + 1
    bullets = [
        f"- {issue[:350]}" + (f" ({count} components)" if count > 1 else "")
        for issue, count in list(by_issue.items())[:8]
    ]
    return "\n\nPrevious output failed validation. Fix these errors in a complete response:\n" + "\n".join(bullets)


async def run_ui_generator(
    request: AgentRequest,
    analysis: AnalysisResult,
    catalog: A2UICatalog,
    sources: list[SourceRef],
    tool_results: dict[str, Any],
    llm_client: BaseLLMClient,
    budget: TokenBudgetManager,
    validation_feedback: list[str] | None = None,
    on_message=None,
) -> dict[str, Any]:
    """Run UI Generator within remaining token budget and return raw JSON payload."""
    task = event_task(request, analysis, catalog)
    # Give edits and repairs the space otherwise used by a design example.
    domain = "" if request.current_ui_spec is not None or validation_feedback else analysis.domain
    if task == "venue":
        system_prompt = VENUE_PROMPT
    elif task == "plan":
        system_prompt = EVENT_PLAN_PROMPT
    else:
        system_prompt = build_ui_system_prompt(domain)
    if on_message is not None:
        system_prompt += (
            '\nWrite the messages key first. Begin with a complete createSurface containing a usable first section '
            'with initialized bindings. For longer tools append sections via updateComponents and updateDataModel. '
            'Write summary and citations after messages.'
        )
    sys_tokens = budget.estimate_text_tokens(system_prompt)
    feedback = ""
    if validation_feedback:
        feedback = _repair_feedback(validation_feedback)
    max_context = budget.remaining_input_tokens() - sys_tokens - budget.estimate_text_tokens(feedback) - 100
    user_msg = build_ui_generator_user_message(
        request=request,
        analysis=analysis,
        catalog=None if task else catalog,
        sources=sources,
        tool_results=tool_results,
        max_context_tokens=max_context,
    ) + feedback

    est_in = sys_tokens + budget.estimate_text_tokens(user_msg)
    remaining_out = budget.reserve_call(estimated_input=est_in, min_output_reserve=250)
    # Reserve headroom for one repair pass when another call remains and budget is tight.
    if not validation_feedback and budget.remaining_calls() > 1 and remaining_out > 1200:
        max_out = min(UI_RESPONSE_TOKENS, max(800, remaining_out - 600))
    else:
        max_out = min(remaining_out, UI_RESPONSE_TOKENS)

    try:
        raw, usage = await llm_client.complete_json(
            role="ui_generator",
            system_prompt=system_prompt,
            user_prompt=user_msg,
            max_tokens=max_out,
            **({"on_message": on_message} if on_message is not None else {}),
        )
    except LLMOutputParseError as exc:
        budget.record_call(
            input_tokens=exc.usage.get("input_tokens", est_in),
            output_tokens=exc.usage.get("output_tokens", 0),
            reasoning_tokens=exc.usage.get("reasoning_tokens", 0),
        )
        raise

    budget.record_call(
        input_tokens=usage.get("input_tokens", est_in),
        output_tokens=usage.get("output_tokens", 0),
        reasoning_tokens=usage.get("reasoning_tokens", 0),
    )
    if task == "venue":
        return build_venue_surface(raw, catalog.catalog_id)
    if task == "plan":
        return build_event_surface(raw, catalog.catalog_id)
    return raw
