from __future__ import annotations

import json
from typing import Any, Callable

from core.tools.base import (
    AccessCategory,
    BaseTool,
    RiskLevel,
    RuntimeMode,
    ToolMetadata,
    Toolset,
    build_tool_metadata,
)
from core.vault import VaultAdapter, VaultError


def _json_result(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


class VaultToolBase(BaseTool):
    def __init__(
        self,
        name: str,
        description: str,
        adapter_factory: Callable[[], VaultAdapter] | None = None,
        metadata: ToolMetadata | None = None,
    ):
        super().__init__(name, description, metadata)
        self._adapter_factory = adapter_factory or VaultAdapter

    def _adapter(self) -> VaultAdapter:
        return self._adapter_factory()

    def _error(self, action: str, error: Exception, error_type: str | None = None) -> str:
        return _json_result(
            {
                "ok": False,
                "tool": self.name,
                "action": action,
                "error_type": error_type or getattr(error, "error_type", "tool_failure"),
                "message": str(error),
            }
        )


class SearchVaultTool(VaultToolBase):
    def __init__(self, adapter_factory: Callable[[], VaultAdapter] | None = None):
        description = (
            "Search the user's read-only local Obsidian Vault for long-term plans, projects, learning notes, "
            "reviews, ideas, or existing knowledge. Results are candidate locations, not verified evidence. "
            "For a concrete answer, call read_vault_page with the candidate path, heading, and line_start "
            "before using the note's contents. Do not treat a search snippet as the complete source."
        )
        super().__init__(
            "search_vault",
            description,
            adapter_factory,
            build_tool_metadata(
                Toolset.VAULT,
                RiskLevel.LOW,
                AccessCategory.READ,
                allowed_modes=(RuntimeMode.CHAT, RuntimeMode.BACKGROUND),
                discovery_terms=("本地知识库", "Obsidian", "学习笔记", "项目资料"),
            ),
        )

    def to_dict(self):
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "Non-empty phrase or keywords to search for in the Vault",
                        },
                        "scopes": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Optional authorized relative directory scopes such as wiki/408",
                        },
                        "limit": {
                            "type": "integer",
                            "minimum": 1,
                            "description": "Maximum candidate count; clamped by Vault configuration",
                        },
                    },
                    "required": ["query"],
                },
            },
        }

    def execute(self, query=None, scopes=None, limit=5, **kwargs):
        if not isinstance(query, str) or not query.strip():
            return self._error("search", ValueError("Missing or invalid query"), "missing_argument")
        try:
            results = self._adapter().search(query=query, scopes=scopes, limit=limit)
            return _json_result(
                {
                    "ok": True,
                    "tool": self.name,
                    "action": "search",
                    "query": query,
                    "count": len(results),
                    "results": results,
                    "result_kind": "candidates",
                    "requires_read": bool(results),
                    "message": (
                        f"Vault search returned {len(results)} candidate(s). "
                        "Read relevant candidates before answering from the Vault."
                    ),
                }
            )
        except VaultError as error:
            return self._error("search", error)
        except (TypeError, ValueError) as error:
            return self._error("search", error, "invalid_argument")
        except Exception as error:
            return self._error("search", error, "vault_unavailable")


class ReadVaultPageTool(VaultToolBase):
    def __init__(self, adapter_factory: Callable[[], VaultAdapter] | None = None):
        description = (
            "Read one authorized Markdown page from the user's local Obsidian Vault. The path must be copied "
            "exactly from a search_vault result; do not guess or construct a path. Prefer passing both heading "
            "and line_start from that result to read only the matched section. Use the returned relative path "
            "and heading as the source citation, and respect truncation metadata."
        )
        super().__init__(
            "read_vault_page",
            description,
            adapter_factory,
            build_tool_metadata(
                Toolset.VAULT,
                RiskLevel.LOW,
                AccessCategory.READ,
                allowed_modes=(RuntimeMode.CHAT, RuntimeMode.BACKGROUND),
                discovery_terms=("读取知识库", "Markdown 原文", "笔记章节"),
            ),
        )

    def to_dict(self):
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "Exact authorized relative Markdown path returned by search_vault",
                        },
                        "heading": {
                            "type": "string",
                            "description": "Optional exact Markdown heading returned by search_vault",
                        },
                        "line_start": {
                            "type": "integer",
                            "minimum": 1,
                            "description": "Optional 1-based heading line returned by search_vault",
                        },
                    },
                    "required": ["path"],
                },
            },
        }

    def execute(self, path=None, heading=None, line_start=None, **kwargs):
        if not isinstance(path, str) or not path.strip():
            return self._error("read", ValueError("Missing or invalid path"), "missing_argument")
        try:
            page = self._adapter().read_page(path, heading=heading, line_start=line_start)
            return _json_result(
                {
                    "ok": True,
                    "tool": self.name,
                    "action": "read",
                    "path": page["path"],
                    "page": page,
                    "content_preview": str(page["content"])[:500],
                    "message": (
                        f"Vault {page['selection']} read successfully: {page['path']}"
                        + (f" > {page['heading']}" if page.get("heading") else "")
                    ),
                }
            )
        except VaultError as error:
            return self._error("read", error)
        except (TypeError, ValueError) as error:
            return self._error("read", error, "invalid_argument")
        except Exception as error:
            return self._error("read", error, "vault_unavailable")
