"""Dedicated, non-secret experiment configuration."""

from __future__ import annotations

import hashlib
import ipaddress
import json
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def canonical_hash(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


class ModelConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    checkpoint: str = Field(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
    revision: str | None = Field(default=None, pattern=r"^[0-9a-f]{40}$")
    endpoint: str | None = None
    served_model: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9_./-]{0,199}$")
    quantization: str | None = Field(default=None, min_length=1, max_length=100)
    runtime: str | None = Field(default=None, pattern=r"^(windows-native|wsl2|linux)$")
    backend: str | None = Field(default=None, min_length=1, max_length=100)
    backend_version: str | None = Field(default=None, min_length=1, max_length=100)
    context_tokens: int | None = Field(default=None, ge=1, le=1000000)
    max_output_tokens: int | None = Field(default=None, ge=1, le=32768)
    preprocessing: str | None = Field(default=None, min_length=1, max_length=300)

    @field_validator("endpoint")
    @classmethod
    def loopback_endpoint(cls, value: str | None) -> str | None:
        if value is None:
            return value
        url = urlsplit(value)
        try:
            is_local = ipaddress.ip_address(url.hostname or "").is_loopback
            port = url.port
        except ValueError as exc:
            raise ValueError("numeric_loopback_required") from exc
        if (
            not is_local or url.scheme != "http" or port is None or port == 0
            or url.username is not None or url.password is not None
            or url.query or url.fragment or url.path.rstrip("/") != "/v1"
        ):
            raise ValueError("local_v1_endpoint_required")
        return value.rstrip("/")

    @model_validator(mode="after")
    def check_budget(self) -> ModelConfig:
        if (self.context_tokens is not None and self.max_output_tokens is not None
                and self.max_output_tokens >= self.context_tokens):
            raise ValueError("output_must_be_less_than_context")
        return self

    def missing_fields(self) -> list[str]:
        return [name for name, value in self.model_dump().items() if value is None]


class BenchmarkConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: int = Field(default=1, ge=1, le=1)
    timeout_seconds: float = Field(default=20.0, gt=0, le=60, allow_inf_nan=False)
    models: dict[str, ModelConfig] = Field(min_length=1, max_length=16)

    @field_validator("models")
    @classmethod
    def model_names(cls, value: dict[str, ModelConfig]) -> dict[str, ModelConfig]:
        import re
        if any(not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", name) for name in value):
            raise ValueError("invalid_model_alias")
        return value


def load_config(path: Path) -> BenchmarkConfig:
    # No dotenv, production config singleton, environment key or proxy lookup.
    return BenchmarkConfig.model_validate(json.loads(path.read_text(encoding="utf-8-sig")))
