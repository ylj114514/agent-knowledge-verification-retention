"""Model connection and bounded execution configuration, without secret values."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class ModelConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    model_name: str = ""
    base_url: str = "https://api.openai.com/v1"
    api_key_env: str = "ENTERPRISE_AGENT_API_KEY"
    temperature: float = Field(default=0, ge=0, le=2)
    max_model_calls: int = Field(default=8, ge=1, le=30)
    max_tool_calls: int = Field(default=18, ge=1, le=100)
    timeout_seconds: float = Field(default=120, ge=1, le=900)
    request_timeout_seconds: float = Field(default=30, ge=1, le=120)
    max_output_tokens: int = Field(default=3000, ge=128, le=16000)
    thinking_mode: Literal["disabled", "enabled"] | None = None

    @field_validator("model_name", "api_key_env")
    @classmethod
    def clean_names(cls, value: str) -> str:
        value = value.strip()
        if "\n" in value or "\r" in value:
            raise ValueError("Configuration names must be one line")
        return value

    @field_validator("api_key_env")
    @classmethod
    def valid_environment_name(cls, value: str) -> str:
        if not value or not value.replace("_", "").isalnum():
            raise ValueError("api_key_env must be an environment variable name")
        return value

    @field_validator("base_url")
    @classmethod
    def safe_connection_url(cls, value: str) -> str:
        parsed = urlsplit(value.strip())
        if parsed.scheme not in {"https", "http"} or not parsed.hostname:
            raise ValueError("base_url must be an HTTP(S) endpoint")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("Do not put credentials or query parameters in base_url")
        return value.strip().rstrip("/")

    @classmethod
    def from_file(cls, path: str | Path) -> "ModelConfig":
        return cls.model_validate(json.loads(Path(path).read_text(encoding="utf-8-sig")))

    def public_dict(self) -> dict:
        """The connection configuration contains the key's name, never its value."""
        return self.model_dump()


def load_config(
    config: ModelConfig | dict | str | Path | None = None,
    root: str | Path = PROJECT_ROOT,
) -> ModelConfig:
    if isinstance(config, ModelConfig):
        return config
    if isinstance(config, dict):
        return ModelConfig.model_validate(config)
    return ModelConfig.from_file(config or Path(root) / "config" / "model.json")


def missing_configuration(config: ModelConfig) -> list[str]:
    """Inspect availability only; secret values must never reach UI or experiment logs."""
    missing = []
    if not config.model_name:
        missing.append("model_name")
    if not os.environ.get(config.api_key_env, "").strip():
        missing.append(f"environment:{config.api_key_env}")
    return missing
