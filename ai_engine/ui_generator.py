"""UI Generator agent runner."""

from __future__ import annotations

from typing import Any

from ai_engine.catalog import A2UICatalog
from ai_engine.context_builder import build_ui_generator_user_message
from ai_engine.llm_client import BaseLLMClient, LLMOutputParseError
from ai_engine.prompts.ui_generator import build_ui_system_prompt
from ai_engine.schemas import AgentRequest, AnalysisResult, SourceRef
from ai_engine.token_budget import TokenBudgetManager
from shared.generation_limits import UI_RESPONSE_TOKENS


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
    # Give edits and repairs the space otherwise used by a design example.
    domain = "" if request.current_ui_spec is not None or validation_feedback else analysis.domain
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
        issues = list(dict.fromkeys(validation_feedback))[:8]
        feedback = "\n\nPrevious output failed validation. Fix these errors:\n- " + "\n- ".join(
            issue[:350] for issue in issues
        )
    max_context = budget.remaining_input_tokens() - sys_tokens - budget.estimate_text_tokens(feedback) - 100
    user_msg = build_ui_generator_user_message(
        request=request,
        analysis=analysis,
        catalog=catalog,
        sources=sources,
        tool_results=tool_results,
        max_context_tokens=max_context,
    ) + feedback

    est_in = sys_tokens + budget.estimate_text_tokens(user_msg)
    max_out = budget.reserve_call(estimated_input=est_in, min_output_reserve=250)

    try:
        raw, usage = await llm_client.complete_json(
            role="ui_generator",
            system_prompt=system_prompt,
            user_prompt=user_msg,
            max_tokens=min(max_out, UI_RESPONSE_TOKENS),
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
    return raw
