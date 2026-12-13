"""UI Generator agent runner."""

from __future__ import annotations

import json
from typing import Any

from ai_engine.catalog import A2UICatalog
from ai_engine.context_builder import build_ui_generator_user_message
from ai_engine.llm_client import BaseLLMClient, LLMOutputParseError
from ai_engine.prompts.ui_generator import build_ui_system_prompt
from ai_engine.response_schema import projected_catalog, ui_schema
from ai_engine.schemas import AgentRequest, AnalysisResult, SourceRef
from ai_engine.token_budget import BudgetExceededError, TokenBudgetManager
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
    options = {}
    available = budget.remaining_input_tokens()
    if getattr(llm_client, "supports_schema", False) is True:
        catalog = projected_catalog(catalog, analysis, request)
        schema = ui_schema(catalog)
        options["response_schema"] = schema
        # Count schema tokens on both calls. Reserve room for feedback and tokenizer drift.
        if not validation_feedback and budget.remaining_calls() > 1:
            available = (available - 1800) // 2
        schema_text = json.dumps(schema, ensure_ascii=False, separators=(",", ":"))
        schema_cost = int(budget.estimate_text_tokens(schema_text) * 1.15) + 300
        system_prompt += (
            "\nUse only the supplied component subset. Text previews bind directly to the same "
            "@path as the input. CheckBox and Switch bind to booleans. List.children is a single "
            "{componentId,path} object for a template. Count completed and remaining from the same "
            "array using filterRows on done=true and done=false respectively. Use plain strings for "
            "ProgressBar.label and Badge.tone. Use a single live total. Avoid unrequested buttons."
        )
    else:
        schema_cost = 0
    if on_message is not None:
        system_prompt += (
            '\nWrite the messages key first. Begin with a complete createSurface containing a usable first section '
            'with initialized bindings. For longer tools append sections via updateComponents and updateDataModel. '
            'Write summary and citations after messages.'
        )
    sys_tokens = budget.estimate_text_tokens(system_prompt) + schema_cost
    feedback = ""
    if validation_feedback:
        issues = list(dict.fromkeys(validation_feedback))[:8]
        feedback = "\n\nPrevious output failed validation. Fix these errors:\n- " + "\n- ".join(
            issue[:350] for issue in issues
        )
    max_context = available - sys_tokens - budget.estimate_text_tokens(feedback) - 100
    user_msg = build_ui_generator_user_message(
        request=request,
        analysis=analysis,
        catalog=catalog,
        sources=sources,
        tool_results=tool_results,
        max_context_tokens=max_context,
    ) + feedback

    est_in = sys_tokens + budget.estimate_text_tokens(user_msg)
    if schema_cost and est_in > available:
        raise BudgetExceededError("Insufficient input budget for the schema, state and repair.")
    max_out = budget.reserve_call(estimated_input=est_in, min_output_reserve=250)

    try:
        raw, usage = await llm_client.complete_json(
            role="ui_generator",
            system_prompt=system_prompt,
            user_prompt=user_msg,
            max_tokens=min(max_out, UI_RESPONSE_TOKENS),
            **options,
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
