from pathlib import Path
from typing import Literal

from pydantic import Field, HttpUrl, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)
    database_url: str = "sqlite+aiosqlite:///./forma.sqlite"
    frontend_origin: str = "http://localhost:3000"
    public_origin: str | None = None
    google_client_id: str = ""
    secure_cookie: bool = False
    agent_url: HttpUrl | None = None
    agent_mode: Literal["team", "http"] = "team"
    team_mcp_url: HttpUrl | None = None
    source_dir: Path = Path("sources")
    turn_seconds: float = Field(default=110, gt=0, le=120)
    input_per_million: float | None = Field(default=None, ge=0)
    output_per_million: float | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, pattern="^[A-Z]{3}$")

    @field_validator("database_url")
    @classmethod
    def use_async_postgres_driver(cls, url: str) -> str:
        # Managed PostgreSQL services commonly omit the SQLAlchemy driver.
        scheme, separator, address = url.partition("://")
        if separator and scheme in {"postgres", "postgresql"}:
            return f"postgresql+asyncpg://{address}"
        return url
