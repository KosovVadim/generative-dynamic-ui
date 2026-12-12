"""UI Generator agent runner."""

from __future__ import annotations

from typing import Any

from ai_engine.catalog import A2UICatalog
from ai_engine.context_builder import build_ui_generator_user_message
from ai_engine.llm_client import BaseLLMClient, LLMOutputParseError
from ai_engine.prompts.ui_generator import build_ui_system_prompt
from ai_engine.schemas import AgentRequest, AnalysisResult, SourceRef
from ai_engine.token_budget import TokenBudgetManager


async def run_ui_generator(
    request: AgentRequest,
    analysis: AnalysisResult,
    catalog: A2UICatalog,
    sources: list[SourceRef],
    tool_results: dict[str, Any],
    llm_client: BaseLLMClient,
    budget: TokenBudgetManager,
    validation_feedback: list[str] | None = None,
) -> dict[str, Any]:
    """Run UI Generator within remaining token budget and return raw JSON payload."""
    system_prompt = build_ui_system_prompt(analysis.domain)
    sys_tokens = budget.estimate_text_tokens(system_prompt)
    max_context = max(800, budget.remaining_input_tokens() - sys_tokens - 100)

    user_msg = build_ui_generator_user_message(
        request=request,
        analysis=analysis,
        catalog=catalog,
        sources=sources,
        tool_results=tool_results,
        max_context_tokens=max_context,
    )
    if validation_feedback:
        feedback = "\n- ".join(error[:200] for error in validation_feedback[:3])
        user_msg += "\n\nRetry with minimal JSON, aim below 550 tokens. Fix:\n- " + feedback

    est_in = sys_tokens + budget.estimate_text_tokens(user_msg)
    max_out = budget.reserve_call(estimated_input=est_in, min_output_reserve=250)
    # Leave space for a complete repair only when another call can fit.
    if (validation_feedback is None and budget.remaining_calls() > 1
            and budget.remaining_input_tokens() >= 2 * est_in + 150 and max_out >= 1800):
        max_out -= 800

    try:
        raw, usage = await llm_client.complete_json(
            role="ui_generator",
            system_prompt=system_prompt,
            user_prompt=user_msg,
            max_tokens=max_out,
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
    # A2UI 1.0 always uses "root". Ignore only an explicit restatement
    # of that default. The full message still goes through schema validation.
    messages = raw.get("messages") if isinstance(raw, dict) else None
    if isinstance(messages, list):
        for message in messages:
            surface = message.get("createSurface") if isinstance(message, dict) else None
            if isinstance(surface, dict) and surface.get("rootId") == "root":
                del surface["rootId"]
    return raw
