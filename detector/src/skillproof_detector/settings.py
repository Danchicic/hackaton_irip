from __future__ import annotations

from typing import Literal

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment configuration. Weights are cached under ``HF_HOME`` (read by huggingface_hub itself)."""

    model_config = SettingsConfigDict(env_prefix="DETECTOR_", extra="ignore", populate_by_name=True)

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
