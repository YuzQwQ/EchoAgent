"""Re-bind Echo's read-only Obsidian Vault to the current machine and folder layout.

Examples:
    python scripts/adapt_vault.py --check
    python scripts/adapt_vault.py --root ../EchoWarehouse
    python scripts/adapt_vault.py --root /path/to/vault --no-auto
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any


SCRIPT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPT_ROOT))

from core.vault.config import (  # noqa: E402
    DEFAULT_CONFIG_PATH,
    DEFAULT_DENIED,
    PROJECT_ROOT,
    VaultRootError,
    discover_vault_layout,
    relative_root_value,
    resolve_vault_root,
)


_TRUE_VALUES = {"1", "true", "yes", "on"}


def _read_config(config_path: Path) -> dict[str, Any]:
    if not config_path.exists():
        return {}
    data = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Vault config must contain a JSON object: {config_path}")
    return data


def _configured_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return isinstance(value, str) and value.strip().casefold() in _TRUE_VALUES


def _authorized_context_files(
    configured: Any,
    root: Path,
    readable_dirs: tuple[str, ...],
    readable_files: tuple[str, ...],
) -> list[str]:
    if not isinstance(configured, list):
        return []
    allowed_dirs = {item.casefold() for item in readable_dirs}
    allowed_files = {item.casefold() for item in readable_files}
    kept: list[str] = []
    for item in configured:
        if not isinstance(item, str) or not item.strip():
            continue
        parts = tuple(part for part in item.strip().replace("\\", "/").split("/") if part)
        if not parts:
            continue
        authorized = (
            parts[0].casefold() in allowed_files
            if len(parts) == 1
            else parts[0].casefold() in allowed_dirs
        )
        if authorized and (root / Path(*parts)).is_file():
            kept.append("/".join(parts))
    return kept


def adapt_config(
    config_path: Path = DEFAULT_CONFIG_PATH,
    *,
    root_override: str | None = None,
    auto_override: bool | None = None,
    write: bool = True,
) -> dict[str, Any]:
    """Resolve the Vault root, rebuild the explicit read boundary, optionally save it."""
    config_path = Path(config_path).expanduser().resolve()
    data = _read_config(config_path)
    env_root = os.getenv("ECHO_VAULT_ROOT")
    raw_root = root_override or env_root or data.get("root") or "auto"
    source = (
        "argument" if root_override else ("env:ECHO_VAULT_ROOT" if env_root else "config")
    )
    root, root_source = resolve_vault_root(
        str(raw_root), config_path=config_path, project_root=PROJECT_ROOT, source=source
    )

    denied = data.get("denied", list(DEFAULT_DENIED))
    if not isinstance(denied, list):
        denied = list(DEFAULT_DENIED)
    layout = discover_vault_layout(root, denied)
    auto = (
        auto_override
        if auto_override is not None
        else _configured_bool(data.get("auto_discover", False))
    )
    context_files = _authorized_context_files(
        data.get("context_files", []), root, layout.readable_dirs, layout.readable_files
    ) or list(layout.context_files)

    updated = dict(data)
    updated["root"] = relative_root_value(root, PROJECT_ROOT)
    updated["auto_discover"] = auto
    updated["context_files"] = context_files[:2]
    updated["readable_dirs"] = list(layout.readable_dirs)
    updated["readable_files"] = list(layout.readable_files)

    before = config_path.read_text(encoding="utf-8") if config_path.exists() else ""
    after = json.dumps(updated, ensure_ascii=False, indent=2) + "\n"
    changed = before != after
    if write and changed:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = config_path.with_name(config_path.name + ".tmp")
        tmp_path.write_text(after, encoding="utf-8")
        os.replace(tmp_path, config_path)

    return {
        "config_path": str(config_path),
        "root": str(root),
        "root_source": root_source,
        "root_config_value": updated["root"],
        "obsidian_vault": layout.is_obsidian,
        "auto_discover": auto,
        "readable_dirs": updated["readable_dirs"],
        "readable_files": updated["readable_files"],
        "context_files": updated["context_files"],
        "skipped_dirs": list(layout.skipped_dirs),
        "page_count": layout.page_count,
        "denied": denied,
        "changed": changed,
        "written": bool(write and changed),
    }


def _format(summary: dict[str, Any]) -> str:
    def values(items: list[str]) -> str:
        return "、".join(items) if items else "（无）"

    return "\n".join(
        [
            f"库根目录   : {summary['root']}",
            f"解析来源   : {summary['root_source']}",
            f"配置值     : {summary['root_config_value']}",
            f"配置文件   : {summary['config_path']}",
            f"Obsidian库 : {'是（检测到 .obsidian）' if summary['obsidian_vault'] else '否（未检测到 .obsidian）'}",
            f"目录自适应 : {'开启' if summary['auto_discover'] else '关闭'}",
            f"可读目录   : {values(summary['readable_dirs'])}",
            f"根级页面   : {values(summary['readable_files'])}",
            f"上下文页面 : {values(summary['context_files'])}",
            f"跳过目录   : {values(summary['skipped_dirs'])}",
            f"Markdown页 : {summary['page_count']}",
            f"拒绝名单   : {values(summary['denied'])}",
            f"结果       : {'已写入配置' if summary['written'] else ('配置无需改动' if not summary['changed'] else '仅检查，未写入')}",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="适配 Echo 的 Obsidian 库目录与授权范围")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="Vault 配置文件路径")
    parser.add_argument("--root", default=None, help="新的库根目录（绝对路径或项目相对路径）")
    parser.add_argument("--check", action="store_true", help="只诊断，不写入配置")
    parser.add_argument("--auto", dest="auto_adapt", action="store_true", default=None, help="开启运行时目录自适应")
    parser.add_argument("--no-auto", dest="auto_adapt", action="store_false", help="关闭运行时目录自适应，固化当前清单")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出诊断结果")
    args = parser.parse_args(argv)

    try:
        summary = adapt_config(
            Path(args.config),
            root_override=args.root,
            auto_override=args.auto_adapt,
            write=not args.check,
        )
    except (OSError, ValueError, VaultRootError, json.JSONDecodeError) as exc:
        print(f"适配失败：{exc}", file=sys.stderr)
        print("可显式指定库目录：python scripts/adapt_vault.py --root <vault path>", file=sys.stderr)
        return 1

    print(json.dumps(summary, ensure_ascii=False, indent=2) if args.json else _format(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
