from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "vault.json"
DEFAULT_DENIED = (
    ".raw",
    ".agent",
    ".agents",
    ".agent_runs",
    ".git",
    ".obsidian",
    "diary",
    "ChatSlices",
)


@dataclass(frozen=True)
class VaultConfig:
    root: Path
    context_files: tuple[str, ...] = ("wiki/hot.md", "index.md")
    readable_dirs: tuple[str, ...] = ("wiki", "plans", "reviews", "ideas")
    readable_files: tuple[str, ...] = ("index.md",)
    denied: tuple[str, ...] = DEFAULT_DENIED
    max_results: int = 8
    max_page_chars: int = 30000


def _string_tuple(value: Any, default: Iterable[str], field_name: str) -> tuple[str, ...]:
    if value is None:
        return tuple(default)
    if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
        raise ValueError(f"Vault config field '{field_name}' must be a list of non-empty strings")
    return tuple(item.strip().replace("\\", "/") for item in value)


def _positive_int(value: Any, default: int, field_name: str) -> int:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"Vault config field '{field_name}' must be a positive integer")
    return value


def load_vault_config(path: str | os.PathLike[str] | None = None) -> VaultConfig:
    config_path = Path(
        path or os.getenv("ECHO_VAULT_CONFIG_FILE") or DEFAULT_CONFIG_PATH
    ).expanduser().resolve()
    data: dict[str, Any] = {}
    if config_path.exists():
        with config_path.open("r", encoding="utf-8") as handle:
            loaded = json.load(handle)
        if not isinstance(loaded, dict):
            raise ValueError("Vault config must contain a JSON object")
        data = loaded

    root_value = os.getenv("ECHO_VAULT_ROOT") or data.get("root")
    if not isinstance(root_value, str) or not root_value.strip():
        raise ValueError("Vault root is not configured")

    return VaultConfig(
        root=Path(root_value).expanduser().resolve(),
        context_files=_string_tuple(data.get("context_files"), ("wiki/hot.md", "index.md"), "context_files"),
        readable_dirs=_string_tuple(data.get("readable_dirs"), ("wiki", "plans", "reviews", "ideas"), "readable_dirs"),
        readable_files=_string_tuple(data.get("readable_files"), ("index.md",), "readable_files"),
        denied=_string_tuple(data.get("denied"), DEFAULT_DENIED, "denied"),
        max_results=_positive_int(data.get("max_results"), 8, "max_results"),
        max_page_chars=_positive_int(data.get("max_page_chars"), 30000, "max_page_chars"),
    )
