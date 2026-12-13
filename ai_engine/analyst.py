"""Analyst agent runner."""

from __future__ import annotations

from ai_engine.context_builder import build_analyst_user_message
from ai_engine.event_plan import clarify_unscoped_birthday
from ai_engine.llm_client import BaseLLMClient, LLMOutputParseError
from ai_engine.prompts.analyst import ANALYST_SYSTEM_PROMPT
from ai_engine.schemas import AgentRequest, AnalysisResult
from ai_engine.token_budget import TokenBudgetManager


async def run_analyst(
    request: AgentRequest,
    llm_client: BaseLLMClient,
    budget: TokenBudgetManager,
) -> AnalysisResult:
    """Run the Analyst agent within the token budget and return validated AnalysisResult."""
    user_msg = build_analyst_user_message(request)
    est_in = budget.estimate_text_tokens(ANALYST_SYSTEM_PROMPT) + budget.estimate_text_tokens(user_msg)
    max_out = min(600, budget.reserve_call(estimated_input=est_in, min_output_reserve=150))

    try:
        raw, usage = await llm_client.complete_json(
            role="analyst",
            system_prompt=ANALYST_SYSTEM_PROMPT,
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
    return clarify_unscoped_birthday(request, AnalysisResult.model_validate(raw))
