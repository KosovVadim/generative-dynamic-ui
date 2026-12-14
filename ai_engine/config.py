"""Configuration settings for AI, RAG, and MCP components."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from shared.generation_limits import INPUT_TOKENS, OUTPUT_TOKENS, PROXY_INPUT_TOKENS
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parent.parent


class AISettings(BaseSettings):
    """Runtime settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_provider: Literal["mock", "aistar", "proxyapi"] = "mock"
    proxyapi_api_key: str = Field(default="", repr=False)
    proxyapi_model: str = "deepseek/deepseek-v4.1-flash-1017"
    ai_star_base_url: str = "https://ai.starimg.ru/v1"
    ai_star_api_key: str = ""
    ai_star_model: str = "deepseek-v4.1-flash-1017"
    web_search_provider: Literal["searxng", "yandex", "tavily"] = "yandex"
    searxng_base_url: str = ""
    web_page_dns: Literal["system", "google"] = "system"
    tavily_api_key: str = Field(default="", repr=False)
    yandex_search_api_key: str = Field(default="", repr=False)
    yandex_search_folder_id: str = ""

    rag_backend: Literal["local", "pgvector"] = "local"
    rag_docs_dir: Path = Field(default=ROOT_DIR / "data" / "docs")
    rag_index_path: Path = Field(default=ROOT_DIR / "data" / "index" / "local_rag_index.json")
    rag_chunk_tokens: int = 400
    rag_chunk_overlap: int = 60
    rag_top_k: int = 5
    database_url: str = ""

    mcp_server_host: str = "127.0.0.1"
    mcp_server_port: int = 8001
    mcp_server_url: str = "http://127.0.0.1:8001/mcp"

    max_agent_steps: int = 4
    max_llm_calls: int = 3
    max_input_tokens: int = Field(default=INPUT_TOKENS, gt=0, le=PROXY_INPUT_TOKENS)
    max_output_tokens: int = Field(default=OUTPUT_TOKENS, gt=0, le=OUTPUT_TOKENS)

    request_timeout_seconds: float = 105.0
    llm_call_timeout_seconds: float = 65.0
    mcp_call_timeout_seconds: float = 4.0

    @model_validator(mode="after")
    def provider_limit(self):
        if self.llm_provider == "proxyapi" and "max_input_tokens" not in self.model_fields_set:
            self.max_input_tokens = PROXY_INPUT_TOKENS
        if self.llm_provider != "proxyapi" and self.max_input_tokens > INPUT_TOKENS:
            raise ValueError("Extended input budget is only available for ProxyAPI schemas")
        return self


@lru_cache(maxsize=1)
def get_settings() -> AISettings:
    """Return cached AISettings instance."""
    return AISettings()
