"""Configuration settings for AI, RAG, and MCP components."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from shared.generation_limits import INPUT_TOKENS, OUTPUT_TOKENS
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parent.parent


class AISettings(BaseSettings):
    """Runtime settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_provider: Literal["mock", "aistar"] = "mock"
    ai_star_base_url: str = "https://ai.starimg.ru/v1"
    ai_star_api_key: str = ""
    byok_allowed_base_urls: str = ""
    ai_star_model: str = "deepseek-v4.1-flash-1017"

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
    max_input_tokens: int = Field(default=INPUT_TOKENS, gt=0, le=INPUT_TOKENS)
    max_output_tokens: int = Field(default=OUTPUT_TOKENS, gt=0, le=OUTPUT_TOKENS)

    request_timeout_seconds: float = 105.0
    llm_call_timeout_seconds: float = 65.0
    mcp_call_timeout_seconds: float = 4.0


@lru_cache(maxsize=1)
def get_settings() -> AISettings:
    """Return cached AISettings instance."""
    return AISettings()
