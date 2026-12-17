"""Pydantic contracts shared across Agent Loop, MCP, RAG, and Backend."""

from __future__ import annotations

from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from shared.clarification import Clarification


class SourceRef(BaseModel):
    """Reference to a grounded RAG chunk or data source."""

    source_id: str
    doc_id: str
    title: str
    version: str = "1.0"
    page: int | None = None
    section: str | None = None
    excerpt: str
    relevance: float = 0.0


class ClarificationState(BaseModel):
    """Task context stored alongside the last unanswered question."""

    goal: str
    intent: str
    parameters: dict[str, Any]
    constraints: list[str]
    missing_fields: list[str]
    deferred_fields: list[str] = Field(default_factory=list)
    web_query: str = Field(default="", max_length=400)
    generate_canvas: bool = False


class DisplayContext(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    width: int = Field(ge=1, le=1000)
    layout: Literal["compact", "wide"]
    pointer: Literal["touch", "fine"]

    def brief(self) -> str:
        return f"Current display: {self.layout}, {self.width} CSS px of usable canvas, {self.pointer} input."


class AgentRequest(BaseModel):
    """Input request from Backend/CLI to the Agent Loop."""

    session_id: str
    user_id: str = "demo-user"
    query: str = Field(min_length=1, max_length=4000)
    use_documents: bool = True
    display: DisplayContext | None = None
    preferences: dict[str, Any] = Field(default_factory=dict)
    history: list[dict[str,str]] = Field(default_factory=list)
    previous_clarification: Clarification | None = None
    clarification_state: ClarificationState | None = None
    current_ui_spec: dict[str, Any] | None = None
    current_data_model: dict[str, Any] | None = None
    params_version: int = 1


class AnalysisResult(BaseModel):
    """Structured output produced by the Analyst agent."""

    domain: str = Field(description="Detected task domain, e.g. budget, workload, travel, comparison, custom")
    interaction: Literal["direct", "spatial", "curate", "calculation", "matrix", "program"] = Field(
        default="direct", description="Independent of domain. Use calculation only for sum(quantity × unit price) with an optional overall cap. Use program for additional formulas.")
    intent: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    constraints: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    resolved_fields: list[str] = Field(default_factory=list)
    deferred_fields: list[str] = Field(default_factory=list)
    clarification: Clarification | None = None
    continues_task: bool = False
    rag_queries: list[str] = Field(default_factory=list)
    web_query: str = Field(default="", max_length=400)
    generate_canvas: bool = False
    needs_flights_tool: bool = False
    flight_params: dict[str, Any] = Field(default_factory=dict)
    suggested_components: list[str] = Field(default_factory=list)


class TokenUsage(BaseModel):
    """Accumulated LLM usage and call count for a single trace."""

    calls_count: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    estimated_cost_usd: float | None = None


class ValidationResult(BaseModel):
    """Result of validating generated A2UI specification."""

    valid: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    sanitized_spec: dict[str, Any] | None = None
    verified_source_ids: list[str] = Field(default_factory=list)


class AgentEvent(BaseModel):
    """SSE/streaming event emitted by the Agent Loop."""

    trace_id: str = Field(default_factory=lambda: uuid4().hex[:12])
    type: Literal[
        "status",
        "analysis",
        "clarification",
        "tool_result",
        "a2ui_spec",
        "a2ui_preview",
        "sources",
        "web_result",
        "usage",
        "error",
        "done",
    ]
    payload: dict[str, Any] = Field(default_factory=dict)
