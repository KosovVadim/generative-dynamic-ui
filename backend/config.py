from pathlib import Path
from typing import Literal

from pydantic import Field, HttpUrl
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)
    database_url: str = "sqlite+aiosqlite:///./forma.sqlite"
    frontend_origin: str = "http://localhost:3000"
    secure_cookie: bool = False
    agent_url: HttpUrl | None = None
    agent_mode: Literal["team", "http"] = "team"
    team_mcp_url: HttpUrl | None = None
    source_dir: Path = Path("sources")
    turn_seconds: float = Field(default=20, gt=0, le=120)
    input_per_million: float | None = Field(default=None, ge=0)
    output_per_million: float | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, pattern="^[A-Z]{3}$")
