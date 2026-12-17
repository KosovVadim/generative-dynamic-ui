"""Public commands and internal NDJSON event contract."""

from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StringConstraints,
    TypeAdapter,
    model_validator,
)

from ai_engine.schemas import ClarificationState, DisplayContext
from ai_engine.web_research import WebReport
from shared.clarification import Clarification
from tools.web_search import WebPage

Key = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]
Revision = Annotated[int, Field(ge=0, le=2**31 - 1)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class NewChat(Strict):
    title: Text = "Новый диалог"


class Edit(Strict):
    revision: Revision
    state: dict[str, object] = Field(min_length=1, max_length=512)


class BYOK(Strict):
    base_url: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    model: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160, pattern=r"^[a-zA-Z0-9._:/-]+$")]
    api_key: SecretStr = Field(min_length=8, max_length=512, exclude=True, repr=False)


class Turn(Strict):
    display: DisplayContext | None = None
    use_memory: bool = True
    use_documents: bool = True
    chat_id: Key
    request_id: Key
    revision: Revision
    message: str = Field(min_length=1, max_length=4000, pattern=r"\S")
    byok: BYOK | None = Field(default=None, exclude=True, repr=False)


class FlightClick(Strict):
    revision: Revision
    component_id: Key
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


class Proposal(Strict):
    kind: Literal["save_memory", "delete_memory", "delete_chat", "clear_canvas"]
    target: Key | None = None
    revision: Revision = 0
    value: Text | None = None
    category: Key = "general"

    @model_validator(mode="after")
    def check_fields(self):
        if (self.kind == "save_memory") != (self.value is not None):
            raise ValueError("Invalid memory value")
        if self.target is None and (self.kind != "save_memory" or self.revision):
            raise ValueError("Missing target")
        return self


class Decision(Strict):
    id: Key
    choice: Literal["approve", "reject"]


class Cancel(Strict):
    run_id: Key


class Stage(Strict):
    type: Literal["stage"]
    name: Literal["analyzing", "searching", "generating"]


class Usage(Strict):
    type: Literal["usage"]
    stage: Literal["analyst", "search_docs", "search_flights", "ui_generator"]
    ms: int = Field(ge=0, le=3600000)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    status: Literal["ok", "error", "timeout"] = "ok"
    model: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9._:/-]{1,128}$")


class WebUsage(Usage):
    stage: Literal["search_web"] = "search_web"


class Evidence(Strict):
    id: Key
    version: str = Field(pattern=r"^[a-f0-9]{64}$")
    title: Text
    page: int | None = Field(default=None, gt=0, le=100000)
    section: Text | None = None
    excerpt: str = Field(min_length=1, max_length=4000)

    @model_validator(mode="after")
    def location(self):
        if (self.page is None) == (self.section is None):
            raise ValueError("Expected page or section")
        return self


class Search(Strict):
    type: Literal["retrieval"]
    hits: list[Evidence] = Field(max_length=5)


class Preview(Strict):
    type: Literal["preview"]
    provisional: bool = False
    a2ui: list[dict] = Field(min_length=1, max_length=64)


class Result(Strict):
    type: Literal["result"]
    answer: str = Field(min_length=1, max_length=16000, pattern=r"\S")
    citations: list[Key] = Field(default_factory=list, max_length=5)
    a2ui: list[dict] = Field(default_factory=list, max_length=64)
    memory: Text | None = None
    keep_canvas_on_empty_search: bool = False
    clarification: Clarification | None = None

    @model_validator(mode="after")
    def clarification_has_no_mutations(self):
        if self.clarification and (self.a2ui or self.memory):
            raise ValueError("A clarification cannot change the canvas or memory")
        return self


class Failure(Strict):
    type: Literal["error"]
    code: Literal["model_error", "search_unavailable", "timeout", "budget_exceeded", "invalid_ui", "provider_auth", "provider_limit", "provider_model", "provider_unavailable", "byok_endpoint_not_allowed"]
    validation_layer: Literal["model_json", "schema", "canvas"] | None = None
    validation_rule: Literal["incomplete", "json", "orphan", "reference", "cycle", "binding",
                             "component", "call", "surface", "wire", "duplicate", "trip"] | None = None


class TeamResult(Result):
    """Internal result from the in-process agent."""

    clarification_state: ClarificationState | None = None
    continues_clarification: bool = False
    web_report: WebReport | None = None
    web_sources: list[WebPage] = Field(default_factory=list, max_length=5)


event_adapter = TypeAdapter(
    Annotated[Stage | Usage | Search | Preview | Result | Failure, Field(discriminator="type")]
)
