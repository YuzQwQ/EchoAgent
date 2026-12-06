"""Create an Obsidian development log after an explicitly completed Echo version."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
VAULT_CONFIG_FILE = PROJECT_ROOT / "config" / "vault.json"
VAULT_CONFIG_MODULE = PROJECT_ROOT / "core" / "vault" / "config.py"
DEV_LOG_SUBDIR = Path("wiki") / "projects" / "Echo" / "dev-log"
FALLBACK_VAULT_ROOT = PROJECT_ROOT.parent / "EchoWarehouse"
VERSION_MARKER = re.compile(
    r"<!--\s*ECHO_VERSION_COMPLETE:\s*(v\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?)\s*-->",
    re.IGNORECASE,
)
SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(api[_-]?key|access[_-]?token|token|authorization|password|secret)"
    r"(\s*[:=]\s*)([^\s`\"']+)",
)
OPENAI_STYLE_KEY = re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b")
BEARER_TOKEN = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{12,}")


def _vault_root() -> Path | None:
    """Resolve the Obsidian Vault root from the same config the Agent uses."""
    try:
        spec = importlib.util.spec_from_file_location("_echo_vault_config", VAULT_CONFIG_MODULE)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        # dataclasses resolve string annotations through sys.modules.
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        data = {}
        if VAULT_CONFIG_FILE.exists():
            loaded = json.loads(VAULT_CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        raw_root = os.getenv("ECHO_VAULT_ROOT") or data.get("root") or "auto"
        root, _ = module.resolve_vault_root(str(raw_root), config_path=VAULT_CONFIG_FILE)
        return Path(root)
    except Exception:
        return None


def _default_log_dir() -> Path:
    configured = os.getenv("ECHO_DEV_LOG_DIR")
    if configured:
        return Path(configured).expanduser()
    return (_vault_root() or FALLBACK_VAULT_ROOT) / DEV_LOG_SUBDIR


def _run_git(cwd: Path, *args: str) -> str:
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=cwd,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        return completed.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _redact(text: str) -> str:
    text = OPENAI_STYLE_KEY.sub("[REDACTED_API_KEY]", text)
    text = BEARER_TOKEN.sub("Bearer [REDACTED]", text)
    return SECRET_ASSIGNMENT.sub(lambda match: f"{match.group(1)}{match.group(2)}[REDACTED]", text)


def _extract_version_and_summary(message: str) -> tuple[str | None, str]:
    match = VERSION_MARKER.search(message or "")
    if not match:
        return None, ""
    version = match.group(1).lower()
    summary = VERSION_MARKER.sub("", message).strip()
    return version, _redact(summary)


def _changed_files(cwd: Path) -> list[str]:
    files: list[str] = []
    for line in _run_git(cwd, "status", "--short").splitlines():
        path = line[3:].strip() if len(line) > 3 else ""
        if path and path not in files:
            files.append(path)
    if files:
        return files[:100]

    for line in _run_git(cwd, "diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD").splitlines():
        path = line.strip()
        if path and path not in files:
            files.append(path)
    return files[:100]


def _build_document(version: str, summary: str, cwd: Path, now: datetime) -> str:
    date_text = now.strftime("%Y-%m-%d")
    branch = _run_git(cwd, "branch", "--show-current") or "unknown"
    commit = _run_git(cwd, "rev-parse", "--short", "HEAD") or "unknown"
    commit_subject = _redact(_run_git(cwd, "log", "-1", "--pretty=%s")) or "unknown"
    files = _changed_files(cwd)

    if re.search(r"(?m)^##\s+", summary):
        summary_block = summary
    else:
        summary_block = f"## 完成内容\n\n{summary or '本次版本总结为空，待补充。'}"

    lines = [
        f"# {date_text} Echo {version}",
        "",
        "> 由 Echo 仓库的 Codex Stop Hook 在版本明确收尾时自动生成。",
        "",
        summary_block,
        "",
        "## 自动采集信息",
        "",
        f"- 版本：`{version}`",
        f"- 日期：`{date_text}`",
        f"- Git 分支：`{branch}`",
        f"- Git 提交：`{commit}`",
        f"- 提交标题：{commit_subject}",
    ]
    if files:
        lines.extend(["- 检测到的变更文件：", *[f"  - `{path}`" for path in files]])
    else:
        lines.append("- 检测到的变更文件：无")
    lines.extend(["", "## 来源", "", "- Echo Codex 版本收尾回复", "- Echo Git 工作区状态", ""])
    return "\n".join(lines)


def _update_index(log_dir: Path, filename: str, version: str, now: datetime) -> None:
    index_path = log_dir / "index.md"
    label = f"{now.strftime('%Y-%m-%d')} Echo {version}"
    entry = f"- [[{Path(filename).stem}|{label}]]"
    if index_path.exists():
        content = index_path.read_text(encoding="utf-8")
    else:
        content = "# Echo 开发日志\n\n## 日志入口\n\n"
    if entry in content:
        return
    placeholder = "当前暂无正式日志。"
    if placeholder in content:
        content = content.replace(placeholder, entry, 1)
    elif "## 模板" in content:
        content = content.replace("## 模板", f"{entry}\n\n## 模板", 1)
    else:
        content = content.rstrip() + f"\n\n{entry}\n"
    index_path.write_text(content, encoding="utf-8")


def process_event(payload: dict[str, Any], log_dir: Path | None = None, now: datetime | None = None) -> dict[str, Any]:
    version, summary = _extract_version_and_summary(str(payload.get("last_assistant_message") or ""))
    if not version:
        return {"continue": True}

    cwd = Path(str(payload.get("cwd") or os.getcwd())).resolve()
    output_dir = (log_dir or _default_log_dir()).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = now or datetime.now().astimezone()
    filename = f"{timestamp.strftime('%Y-%m-%d')}-Echo-{version}.md"
    target = output_dir / filename

    if target.exists():
        return {
            "continue": True,
            "systemMessage": f"Echo {version} development log already exists; it was not overwritten: {target}",
        }

    document = _build_document(version, summary, cwd, timestamp)
    try:
        with target.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(document)
        _update_index(output_dir, filename, version, timestamp)
    except Exception:
        target.unlink(missing_ok=True)
        raise

    return {
        "continue": True,
        "systemMessage": f"Echo {version} development log created: {target}",
    }


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            raise ValueError("Hook input must be a JSON object")
        result = process_event(payload)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"continue": True, "systemMessage": f"Echo development log hook failed: {exc}"}, ensure_ascii=False))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
