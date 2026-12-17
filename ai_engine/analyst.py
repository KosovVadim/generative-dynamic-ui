"""Analyst agent runner."""

from __future__ import annotations

import json

from ai_engine import workspace
from ai_engine.catalog import get_catalog
from ai_engine.records import mcp_candidate
from ai_engine.context_builder import build_analyst_user_message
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
    structured = getattr(llm_client, "supports_schema", False) is True
    # Responses already receives the schema. Showing every default encourages verbose output.
    system = ANALYST_SYSTEM_PROMPT.partition("\nShape (")[0] if structured else ANALYST_SYSTEM_PROMPT
    system += (
        "\nPersistence is automatic. Choose controls for the requested workflow. Preserve supplied "
        "records, requested examples and calculations. Prefer Kanban for stage boards, "
        "List with CheckBox for checklists. Avoid empty grids for populated tasks."
    )
    if mcp_candidate(request):
        system += (
            "\nOnly when explicitly asked to expose a new register to agents through MCP, "
            "use domain record_app and parameters.mcp=true. Mere mentions, explanations and "
            "negations do not qualify. Infer parameters.fields as 1-10 objects {key,label,format}, "
            "unique lowercase English snake_case keys excluding id, localized labels, format text "
            "or number. Put supplied records or explicitly requested samples in parameters.rows "
            "as objects matching all fields, without id. Otherwise use an empty array."
        )
    schema_tokens = 0
    if structured:
        system = system.replace("Set suggested_components to [].",
            "For direct A2UI select up to 12 useful component types in suggested_components, including all controls, "
            "displays and charts needed. Choose from: " + ", ".join(sorted(get_catalog().components)))
        system += (
            "\nFor a full personal itinerary with overnight stays, day plans, places and estimated "
            "expenses use domain overnight_itinerary. Use no rag_queries for rough estimates. Optional budget or party size can be estimated "
            "with explicit assumptions. Preserve this domain after clarification. Use other domains for "
            "simple maps, standalone calculators, booking, live searches or different workflows."
        )
        if workspace.enabled() and not request.current_ui_spec and not mcp_candidate(request):
            system += workspace.ROUTING
        system += (
            "\nReturn the smallest complete handoff. Give domain, interaction and one short intent. "
            "Always emit rag_queries. Requests about local documents require a nonempty search query "
            "even when web search is forbidden. Omit other empty/default fields. "
            "Include all applicable constraints, blocking inputs, tool arguments, "
            "resolved/deferred keys and continuation flags. The builder sees the original request. "
            "Leave generated examples, content and implementation to the builder unless the MCP schema requires rows. "
            "Keep supplied records and exact quantities. For program, overnight_itinerary or compact "
            "plans omit suggested_components; their compilers choose components."
        )
        schema_tokens = budget.estimate_text_tokens(json.dumps(AnalysisResult.model_json_schema()))
    est_in = budget.estimate_text_tokens(system) + budget.estimate_text_tokens(user_msg) + schema_tokens
    max_out = min(600, budget.reserve_call(estimated_input=est_in, min_output_reserve=150))

    try:
        raw, usage = await llm_client.complete_json(
            role="analyst",
            system_prompt=system,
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
    return AnalysisResult.model_validate(raw)
