from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import AliasChoices, Field, SecretStr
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
    """Environment configuration. Weights are cached under ``HF_HOME`` (read by huggingface_hub itself)."""

    model_config = SettingsConfigDict(env_prefix="DETECTOR_", extra="ignore", populate_by_name=True)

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
        yaml_settings = InitSettingsSource(settings_cls, init_kwargs=settings_section("detector"))
        return init_settings, env_settings, dotenv_settings, yaml_settings, file_secret_settings

    model: Literal["code", "text"]
    enabled: bool = True
    service_token: SecretStr = SecretStr("")
    hf_token: SecretStr | None = Field(default=None, validation_alias=AliasChoices("HF_TOKEN", "hf_token"))

    num_threads: int = Field(default=2, ge=1, le=64)
    batch_size: int = Field(default=4, ge=1, le=64)
    max_files: int = Field(default=1000, ge=1)
    max_total_chars: int = Field(default=1_000_000, ge=1)
    timeout_s: float = Field(default=600.0, gt=0)
    load_retry_s: float = Field(default=60.0, gt=0)
    log_level: str = Field(default="INFO", validation_alias=AliasChoices("LOG_LEVEL", "DETECTOR_LOG_LEVEL"))

    @property
    def max_body_bytes(self) -> int:
        # JSON may escape every non-ASCII character as \uXXXX (6 bytes); plus room for paths and keys.
        return self.max_total_chars * 6 + 256 * self.max_files + 1024 * 1024
