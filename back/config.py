"""Backend settings loaded from root .env via pydantic-settings."""

from __future__ import annotations

from pathlib import Path
from secrets import token_hex
from typing import ClassVar, Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["development", "production"] = "development"
    database_url: str = f"sqlite+aiosqlite:///{(ROOT_DIR / 'back' / 'planable.db').as_posix()}"
    cors_origins: str = ""
    allowed_hosts: str = "localhost,127.0.0.1"
    session_signing_key: SecretStr = SecretStr("")
    agent_rate_limit_per_min: int = Field(default=20, ge=0)
    session_ttl_seconds: ClassVar[int] = 30 * 24 * 60 * 60

    @model_validator(mode="after")
    def require_production_settings(self):
        key = self.session_signing_key.get_secret_value()
        if self.production and (len(key) < 64 or not self.allowed_host_list or any("*" in host for host in self.allowed_host_list)):
            raise ValueError("Production requires a 64+ character SESSION_SIGNING_KEY and explicit ALLOWED_HOSTS")
        if not key:
            self.session_signing_key = SecretStr(token_hex(32))
        return self

    @property
    def production(self) -> bool:
        return self.app_env == "production"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def allowed_host_list(self) -> list[str]:
        return [h.strip() for h in self.allowed_hosts.split(",") if h.strip()]

    @property
    def resolved_database_url(self) -> str:
        # Resolve relative sqlite path from repo root so uvicorn works regardless of cwd
        prefix = "sqlite+aiosqlite:///./"
        if self.database_url.startswith(prefix):
            rel = self.database_url[len(prefix):]
            return f"sqlite+aiosqlite:///{(ROOT_DIR / rel).resolve().as_posix()}"
        return self.database_url


settings = Settings()
