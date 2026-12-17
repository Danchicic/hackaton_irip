import os
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import Field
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


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class LogFormat(StrEnum):
    CONSOLE = "console"
    JSON = "json"


class AgentClientKind(StrEnum):
    FAKE = "fake"
    HTTP = "http"


class SandboxProviderSetting(StrEnum):
    LOCAL_DOCKER = "local_docker"
    VM = "vm"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=_REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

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
        yaml_settings = InitSettingsSource(settings_cls, init_kwargs=settings_section("backend"))
        return init_settings, env_settings, dotenv_settings, yaml_settings, file_secret_settings

    env: Environment = Environment.DEVELOPMENT
    app_timezone: str = "Europe/Moscow"
    log_format: LogFormat = LogFormat.CONSOLE
    log_level: str = "INFO"

    database_url: str = "postgresql+asyncpg://skillproof:skillproof@localhost:55432/skillproof"
    redis_url: str = "redis://localhost:56379/0"

    s3_endpoint: str = "http://localhost:59000"
    s3_public_endpoint: str = "http://localhost:59000"
    s3_access_key: str = "skillproof"
    s3_secret_key: str = "skillproof-secret"
    s3_region: str = "us-east-1"
    s3_bucket_methodology: str = "methodology"
    s3_bucket_submissions: str = "submissions"
    s3_bucket_logs: str = "logs"

    jwt_secret: str = "change-me-dev-secret-at-least-32-bytes!!"
    jwt_algorithm: str = "HS256"
    access_token_ttl_s: int = 15 * 60
    refresh_token_ttl_days: int = 30
    cookie_secure: bool = True

    agent_client: AgentClientKind = AgentClientKind.FAKE
    agents_url: str = "http://localhost:8100"
    agents_service_token: str = "dev-agents-token"
    agents_timeout_s: float = 30.0
    agent_inspect_timeout_s: float = 5.0
    agent_poll_interval_s: int = 15
    fake_agent_delay_s: float = 0.3
    fake_review_duration_s: float = 5.0

    sandbox_provider: SandboxProviderSetting = SandboxProviderSetting.LOCAL_DOCKER
    sandbox_image: str = "docker:27-dind"
    sandbox_cpus: float = 2.0
    sandbox_memory_mb: int = 4096
    sandbox_disk_mb: int = 10240
    sandbox_ttl_s: int = 4 * 3600
    sandbox_token_ttl_s: int = 6 * 3600
    sandbox_chat_token_ttl_s: int = 3600
    sandbox_gateway_url: str = "http://localhost:8000/internal/sandboxes"
    sandbox_workdir: str = "/workspace/repo"

    pipeline_concurrency: int = 2
    clone_timeout_s: int = 120
    build_timeout_s: int = 600
    up_timeout_s: int = 180
    max_repo_archive_mb: int = 50
    max_upload_mb: int = 20
    # Limits for uploaded project ZIPs (checked before anything is unpacked).
    max_archive_files: int = 2000
    max_archive_unpacked_mb: int = 200
    max_archive_ratio: int = 200  # zip-bomb guard: uncompressed / compressed size of one entry

    similarity_moderate: float = Field(default=0.3, ge=0, le=1)
    similarity_high: float = Field(default=0.5, ge=0, le=1)

    github_check_enabled: bool = True
    individual_questions_batch: int = 3

    # AI-generation probability (docs/specs/irip-final/04-ai-detection.md). Off unless the detectors run.
    ai_detection_code_enabled: bool = False
    ai_detection_text_enabled: bool = False
    detector_code_url: str = "http://detector-code:8200"
    detector_text_url: str = "http://detector-text:8200"
    detector_service_token: str = "dev-detector-token"
    detector_timeout_s: float = 300.0
    ai_detection_max_attempts: int = Field(default=4, ge=1)
    ai_detection_retry_base_s: int = Field(default=30, ge=1)
    ai_detection_lease_s: int = Field(default=900, ge=60)  # a «running» claim older than this is retaken
    ai_detection_max_code_files: int = 400
    ai_detection_max_code_mb: int = 2
    ai_detection_min_text_letters: int = 100


@lru_cache
def get_settings() -> Settings:
    return Settings()
