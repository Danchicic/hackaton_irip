"""Service configuration: environment variables, the root .env, then the root settings.yaml."""

import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, InitSettingsSource, PydanticBaseSettingsSource, SettingsConfigDict

# Repository root when the service runs from a checkout; inside an image the files are mounted elsewhere.
_REPO_ROOT = Path(__file__).resolve().parents[3]


def settings_section(service: str) -> dict[str, Any]:
    """Section <APP_ENV>.<service> of the root settings.yaml (APP_ENV defaults to `local`); empty if absent.

    The file is SKILLPROOF_SETTINGS_FILE (compose mounts it) or settings.yaml in the repository root.
    """
    explicit = os.environ.get("SKILLPROOF_SETTINGS_FILE")
    path = Path(explicit) if explicit else _REPO_ROOT / "settings.yaml"
    if not path.is_file():
        if explicit:
            raise FileNotFoundError(f"SKILLPROOF_SETTINGS_FILE={explicit} does not exist")
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return dict((data.get(os.environ.get("APP_ENV") or "local") or {}).get(service) or {})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=_REPO_ROOT / ".env", extra="ignore")

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # Environment > root .env > settings.yaml > defaults below.
        yaml_settings = InitSettingsSource(settings_cls, init_kwargs=settings_section("agents"))
        return init_settings, env_settings, dotenv_settings, yaml_settings, file_secret_settings

    app_env: Literal["dev", "local", "prod", "test"] = "local"
    log_format: Literal["console", "json"] = "console"
    log_level: str = "INFO"
    port: int = 8100

    # Service-to-service authentication: backend sends `Authorization: Bearer <token>`.
    agents_service_token: SecretStr = SecretStr("dev-agents-token")

    database_url: str = "postgresql+psycopg://agents:agents@localhost:55433/agents"

    qdrant_url: str = "http://localhost:56333"
    qdrant_api_key: SecretStr | None = None
    qdrant_collection_prefix: str = "teacher_memory"
    qdrant_timeout_s: int = 5

    # Model provider. `fake` is deterministic and works without network.
    llm_provider: Literal["fake", "openai"] = "fake"
    openai_base_url: str | None = None
    openai_api_key: SecretStr | None = None
    llm_model: str = "gpt-4o-mini"
    llm_temperature: float = 0.0
    llm_timeout_s: float = 60.0
    llm_max_retries: int = 3
    llm_structured_method: Literal["function_calling", "json_schema", "json_mode"] = "function_calling"
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 256

    # Sandbox access. `gateway` calls backend /internal/sandboxes; `fake` serves a
    # built-in synthetic app for local demos without backend.
    sandbox_client: Literal["gateway", "fake"] = "gateway"
    # Backend base URL: relative gateway_url values are resolved against it, absolute ones must match it.
    backend_url: str = "http://localhost:8000"
    sandbox_timeout_s: float = 60.0
    sandbox_restart_cmd: list[str] = Field(default_factory=lambda: ["docker", "compose", "restart"])

    document_max_bytes: int = 25 * 1024 * 1024
    document_text_limit: int = 200_000
    document_download_timeout_s: float = 30.0

    # Run limits.
    review_run_timeout_s: float = 900.0
    chat_run_timeout_s: float = 300.0
    max_tool_calls_per_run: int = 80
    max_tool_calls_per_chat_message: int = 12
    max_steps_per_requirement: int = 6
    graph_recursion_limit: int = 80
    graph_max_concurrency: int = 4
    token_budget_per_run: int = 400_000
    tool_output_limit: int = 4000

    # Worker / queue.
    worker_concurrency: int = 2
    worker_lease_s: int = 60
    worker_poll_interval_s: float = 2.0
    max_recoveries: int = 2
    memory_resync_interval_s: float = 60.0

    @field_validator("openai_base_url", "openai_api_key", "qdrant_api_key", mode="before")
    @classmethod
    def _empty_is_none(cls, value: object) -> object:
        # `OPENAI_API_KEY=` in .env means "not set", not an empty key.
        return None if value == "" else value


@lru_cache
def get_settings() -> Settings:
    return Settings()
