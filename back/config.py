"""Backend settings loaded from root .env via pydantic-settings."""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar, List

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    backend_host: str = "0.0.0.0"
    backend_port: int = 8000
    database_url: str = f"sqlite+aiosqlite:///{(ROOT_DIR / 'back' / 'planable.db').as_posix()}"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    agent_rate_limit_per_min: ClassVar[int] = 20

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def resolved_database_url(self) -> str:
        # Resolve relative sqlite path from repo root so uvicorn works regardless of cwd
        prefix = "sqlite+aiosqlite:///./"
        if self.database_url.startswith(prefix):
            rel = self.database_url[len(prefix):]
            return f"sqlite+aiosqlite:///{(ROOT_DIR / rel).resolve().as_posix()}"
        return self.database_url


settings = Settings()
