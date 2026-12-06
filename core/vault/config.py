from __future__ import annotations

import json
import os
import re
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
DEFAULT_CONTEXT_FILES = ("wiki/hot.md", "index.md")
DEFAULT_READABLE_DIRS = ("wiki", "plans", "reviews", "ideas")
DEFAULT_READABLE_FILES = ("index.md",)

VAULT_MARKER = ".obsidian"
VAULT_DIR_NAME = "EchoWarehouse"
AUTO_ROOT_VALUES = frozenset({"", "auto", "detect", "@auto"})
CONTEXT_PREFERENCES = ("index.md", "readme.md", "welcome.md", "欢迎.md", "home.md", "首页.md")
_ENV_PLACEHOLDER = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})
_FALSE_VALUES = frozenset({"0", "false", "no", "off"})
_MAX_SCAN_PAGES = 20000


class VaultRootError(ValueError):
    """Raised when the Obsidian Vault directory cannot be resolved or read."""


@dataclass(frozen=True)
class VaultConfig:
    root: Path
    context_files: tuple[str, ...] = DEFAULT_CONTEXT_FILES
    readable_dirs: tuple[str, ...] = DEFAULT_READABLE_DIRS
    readable_files: tuple[str, ...] = DEFAULT_READABLE_FILES
    denied: tuple[str, ...] = DEFAULT_DENIED
    max_results: int = 8
    max_page_chars: int = 30000
    auto_discover: bool = False
    root_source: str = "config"


@dataclass(frozen=True)
class VaultLayout:
    root: Path
    readable_dirs: tuple[str, ...]
    readable_files: tuple[str, ...]
    context_files: tuple[str, ...]
    skipped_dirs: tuple[str, ...]
    page_count: int
    is_obsidian: bool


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


def _bool_setting(value: Any, default: bool, field_name: str = "auto_discover") -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().casefold()
        if normalized in _TRUE_VALUES:
            return True
        if normalized in _FALSE_VALUES:
            return False
    raise ValueError(f"Vault config field '{field_name}' must be a boolean")


def _expand_value(value: str) -> str:
    expanded = _ENV_PLACEHOLDER.sub(lambda match: os.getenv(match.group(1), ""), value.strip())
    return os.path.expandvars(expanded).strip()


def _project_bases(config_path: Path, project_root: Path) -> list[Path]:
    """Project roots a relative Vault root is interpreted against.

    The current working directory is intentionally excluded: a project-level
    config must not silently switch Vaults when a process starts elsewhere.
    """
    candidates = [project_root, config_path.parent.parent]
    env_project = os.getenv("ECHO_PROJECT_ROOT")
    if env_project:
        candidates.insert(0, Path(env_project).expanduser().resolve())
    bases: list[Path] = []
    for candidate in candidates:
        resolved = candidate.expanduser().resolve()
        if resolved not in bases:
            bases.append(resolved)
    return bases


def detect_vault_root(
    *,
    config_path: Path | None = None,
    project_root: Path = PROJECT_ROOT,
) -> Path | None:
    """Locate a Vault on this machine without a machine-specific absolute path.

    Detection is deliberately shallow: it only looks at workspace siblings and
    one level below them, and prefers directories carrying an ``.obsidian`` folder.
    """
    config_path = (config_path or DEFAULT_CONFIG_PATH).resolve()
    project_root = project_root.resolve()
    candidates: list[Path] = []

    def add(path: Path | str) -> None:
        try:
            resolved = Path(path).expanduser().resolve()
        except (OSError, ValueError):
            return
        if resolved not in candidates:
            candidates.append(resolved)

    env_root = os.getenv("ECHO_VAULT_ROOT")
    if env_root:
        add(env_root)
    # Workspace-local candidates win over anything found near the process cwd.
    local: list[Path] = []
    for base in _project_bases(config_path, project_root):
        for parent in (base, base.parent, base.parent.parent):
            local.append(parent / VAULT_DIR_NAME)
        local.append(base / "vault")
    cwd = Path.cwd().resolve()
    for candidate in [*local, cwd / VAULT_DIR_NAME, cwd.parent / VAULT_DIR_NAME]:
        add(candidate)

    scan_roots = {
        project_root.parent,
        project_root.parent.parent,
        config_path.parent.parent.parent,
    }
    for scan_root in scan_roots:
        try:
            children = sorted(
                (child for child in scan_root.iterdir() if child.is_dir() and not child.name.startswith(".")),
                key=lambda child: child.name.casefold(),
            )
        except OSError:
            continue
        for child in children:
            if (child / VAULT_MARKER).is_dir():
                add(child)

    for candidate in candidates:
        if candidate.is_dir() and (candidate / VAULT_MARKER).is_dir():
            return candidate
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return None


def resolve_vault_root(
    value: str,
    *,
    config_path: Path | None = None,
    project_root: Path = PROJECT_ROOT,
    source: str = "config",
) -> tuple[Path, str]:
    """Resolve a configured Vault root to an existing directory.

    Accepts absolute paths, ``~`` paths, ``${ENV_VAR}`` / ``%ENV_VAR%`` placeholders,
    paths relative to the project root (``../EchoWarehouse``), and ``auto`` detection.
    """
    config_path = (config_path or DEFAULT_CONFIG_PATH).resolve()
    project_root = project_root.resolve()
    raw = _expand_value(value)
    if raw.casefold() in AUTO_ROOT_VALUES:
        detected = detect_vault_root(config_path=config_path, project_root=project_root)
        if detected is None:
            raise VaultRootError(
                "No Obsidian Vault directory was found. Set ECHO_VAULT_ROOT or the "
                "'root' field in config/vault.json, or run scripts/adapt_vault.py --root <path>."
            )
        return detected, "auto-detect"

    path = Path(raw).expanduser()
    if path.is_absolute():
        candidates = [path.resolve()]
    else:
        bases = _project_bases(config_path, project_root)
        candidates = [(base / path).resolve() for base in bases]
        if ".." not in path.parts:
            # A bare folder name may live next to the project rather than inside it.
            candidates += [(base.parent / path).resolve() for base in bases]
        candidates = list(dict.fromkeys(candidates))
    for candidate in candidates:
        if candidate.is_dir():
            return candidate, f"{source}:{raw}"
    # Only relocate to a detected Vault with the same folder name, so a moved
    # workspace can never silently redirect Echo to an unrelated Vault.
    detected = detect_vault_root(config_path=config_path, project_root=project_root)
    if detected is not None and path.name.casefold() == detected.name.casefold():
        return detected, f"auto-fallback:{raw}"
    raise VaultRootError(
        f"Vault root does not exist or is not a directory: {candidates[0]} "
        f"(from '{raw}', checked {len(candidates)} candidate location(s))"
    )


def _count_markdown(directory: Path, denied: set[str]) -> int:
    count = 0
    for current, dir_names, file_names in os.walk(directory, followlinks=False):
        current_path = Path(current)
        dir_names[:] = sorted(
            (
                name
                for name in dir_names
                if not name.startswith(".")
                and name.casefold() not in denied
                and not (current_path / name).is_symlink()
            ),
            key=str.casefold,
        )
        count += sum(
            1
            for name in file_names
            if name.casefold().endswith(".md") and not (current_path / name).is_symlink()
        )
        if count >= _MAX_SCAN_PAGES:
            break
    return count


def discover_vault_layout(root: Path | str, denied: Iterable[str] = DEFAULT_DENIED) -> VaultLayout:
    """Build an explicit, denied-filtered read boundary from the current Vault layout.

    Only top-level directories and root-level Markdown files are considered, so a new
    folder in the Vault becomes searchable after the config is reloaded while hidden
    folders, denied names and symlinks stay outside the boundary.
    """
    vault_root = Path(root).expanduser().resolve()
    if not vault_root.is_dir():
        raise VaultRootError(f"Vault root does not exist or is not a directory: {vault_root}")
    denied_set = {item.casefold().replace("\\", "/").strip("/") for item in denied}
    readable_dirs: list[str] = []
    readable_files: list[str] = []
    skipped_dirs: list[str] = []
    page_count = 0
    try:
        entries = sorted(vault_root.iterdir(), key=lambda item: item.name.casefold())
    except OSError as exc:
        raise VaultRootError(f"Unable to inspect Vault root: {vault_root}") from exc

    for entry in entries:
        name = entry.name
        if name.startswith(".") or name.casefold() in denied_set:
            if entry.is_dir():
                skipped_dirs.append(name)
            continue
        if entry.is_symlink():
            if entry.is_dir():
                skipped_dirs.append(name)
            continue
        if entry.is_dir():
            count = _count_markdown(entry, denied_set)
            if count:
                readable_dirs.append(name)
                page_count += count
            else:
                skipped_dirs.append(name)
        elif entry.is_file() and entry.suffix.casefold() == ".md":
            readable_files.append(name)
            page_count += 1

    folded_files = {name.casefold(): name for name in readable_files}
    preferred = [folded_files[key] for key in CONTEXT_PREFERENCES if key in folded_files]
    context_files = tuple((preferred or readable_files)[:2])
    return VaultLayout(
        root=vault_root,
        readable_dirs=tuple(readable_dirs),
        readable_files=tuple(readable_files),
        context_files=context_files,
        skipped_dirs=tuple(skipped_dirs),
        page_count=page_count,
        is_obsidian=(vault_root / VAULT_MARKER).is_dir(),
    )


def _authorized_context_files(
    context_files: tuple[str, ...],
    root: Path,
    readable_dirs: tuple[str, ...],
    readable_files: tuple[str, ...],
) -> tuple[str, ...]:
    allowed_dirs = {item.casefold() for item in readable_dirs}
    allowed_files = {item.casefold() for item in readable_files}
    kept: list[str] = []
    for item in context_files:
        parts = tuple(part for part in item.split("/") if part)
        if not parts:
            continue
        authorized = (
            parts[0].casefold() in allowed_files
            if len(parts) == 1
            else parts[0].casefold() in allowed_dirs
        )
        if authorized and (root / Path(*parts)).is_file():
            kept.append(item)
    return tuple(kept)


def load_vault_config(
    path: str | os.PathLike[str] | None = None,
    *,
    project_root: Path = PROJECT_ROOT,
) -> VaultConfig:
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

    env_root = os.getenv("ECHO_VAULT_ROOT")
    root_value = env_root or data.get("root") or "auto"
    if not isinstance(root_value, str) or not root_value.strip():
        raise ValueError("Vault root is not configured")
    root, root_source = resolve_vault_root(
        root_value,
        config_path=config_path,
        project_root=project_root,
        source="env:ECHO_VAULT_ROOT" if env_root else "config",
    )

    denied = _string_tuple(data.get("denied"), DEFAULT_DENIED, "denied")
    context_files = _string_tuple(data.get("context_files"), DEFAULT_CONTEXT_FILES, "context_files")
    readable_dirs = _string_tuple(data.get("readable_dirs"), DEFAULT_READABLE_DIRS, "readable_dirs")
    readable_files = _string_tuple(data.get("readable_files"), DEFAULT_READABLE_FILES, "readable_files")
    auto_discover = _bool_setting(
        os.getenv("ECHO_VAULT_AUTO_DISCOVER") or None,
        _bool_setting(data.get("auto_discover"), False),
    )

    if auto_discover:
        layout = discover_vault_layout(root, denied)
        readable_dirs = layout.readable_dirs
        readable_files = layout.readable_files
        existing = _authorized_context_files(context_files, root, readable_dirs, readable_files)
        context_files = existing or layout.context_files

    return VaultConfig(
        root=root,
        context_files=context_files,
        readable_dirs=readable_dirs,
        readable_files=readable_files,
        denied=denied,
        max_results=_positive_int(data.get("max_results"), 8, "max_results"),
        max_page_chars=_positive_int(data.get("max_page_chars"), 30000, "max_page_chars"),
        auto_discover=auto_discover,
        root_source=root_source,
    )


def describe_vault_config(config: VaultConfig) -> dict[str, Any]:
    """Small diagnostic payload for health checks and the adaptation CLI."""
    root = config.root
    return {
        "root": str(root),
        "root_source": config.root_source,
        "exists": root.is_dir(),
        "obsidian_vault": (root / VAULT_MARKER).is_dir(),
        "auto_discover": config.auto_discover,
        "readable_dirs": list(config.readable_dirs),
        "readable_files": list(config.readable_files),
        "context_files": list(config.context_files),
        "missing_context_files": [
            item for item in config.context_files if not (root / Path(item)).is_file()
        ],
        "denied": list(config.denied),
    }


def relative_root_value(root: Path | str, project_root: Path = PROJECT_ROOT) -> str:
    """Express a Vault root relative to the project root when both share a drive."""
    vault_root = Path(root).expanduser().resolve()
    try:
        return Path(os.path.relpath(vault_root, project_root.resolve())).as_posix()
    except ValueError:
        return str(vault_root)
