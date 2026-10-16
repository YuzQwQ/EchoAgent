from __future__ import annotations

import json
from typing import Callable

from config import config
from core.learning import LearningError, LearningStore
from core.memory import MemoryManager
from core.tools.base import (
    AccessCategory,
    BaseTool,
    RiskLevel,
    RuntimeMode,
    ToolRegistry,
    Toolset,
    build_tool_metadata,
)


def _result(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False)


class SearchToolsTool(BaseTool):
    def __init__(self, registry_factory: Callable[[], ToolRegistry]):
        super().__init__(
            "search_tools",
            (
                "Discover canonical Echo tools by capability before using them. Call this when the user "
                "requests a real-world fact or action and the required tool schema is not currently visible. "
                "This returns candidates only; use a returned canonical tool in a later tool-call round. "
                "Do not call search_tools again when a returned candidate already matches the requested capability. "
                "Call the tool now instead of replying with a plan to inspect or act later; a follow-up that "
                "continues a previous tool operation still requires fresh discovery in the new chat turn. "
                "用于按能力查找工具、工具目录和工具发现。"
            ),
            build_tool_metadata(
                Toolset.CORE,
                RiskLevel.LOW,
                AccessCategory.READ,
                allowed_modes=(RuntimeMode.CHAT, RuntimeMode.BACKGROUND),
            ),
        )
        self._registry_factory = registry_factory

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
                            "maxLength": config.TOOL_DISCOVERY_MAX_QUERY_CHARS,
                            "description": "Capability or operation to discover, not the complete user message",
                        },
                        "limit": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": config.TOOL_DISCOVERY_MAX_RESULTS,
                        },
                    },
                    "required": ["query"],
                    "additionalProperties": False,
                },
            },
        }

    def execute(self, query=None, limit=5, **kwargs):
        try:
            matches = self._registry_factory().search_catalog(query, limit)
            return _result(
                {
                    "ok": True,
                    "tool": self.name,
                    "action": "discover",
                    "count": len(matches),
                    "matches": matches,
                    "message": f"Found {len(matches)} registered tool candidate(s).",
                }
            )
        except ValueError as error:
            return _result(
                {
                    "ok": False,
                    "tool": self.name,
                    "action": "discover",
                    "error_type": "invalid_argument",
                    "message": str(error),
                }
            )


class SearchConversationHistoryTool(BaseTool):
    def __init__(self, memory_factory: Callable[[], MemoryManager]):
        super().__init__(
            "search_conversation_history",
            (
                "Search the current Echo session's active, archived, and summarized conversation history. "
                "Use only when prior conversation details are relevant. Results are bounded excerpts and "
                "must not be treated as content from another workspace or session. "
                "用于搜索、回忆和检索当前会话的历史对话。"
            ),
            build_tool_metadata(Toolset.CORE, RiskLevel.LOW, AccessCategory.READ),
        )
        self._memory_factory = memory_factory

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
                            "maxLength": config.HISTORY_SEARCH_MAX_QUERY_CHARS,
                        },
                        "limit": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": config.HISTORY_SEARCH_MAX_RESULTS,
                        },
                    },
                    "required": ["query"],
                    "additionalProperties": False,
                },
            },
        }

    def execute(self, query=None, limit=5, **kwargs):
        try:
            results = self._memory_factory().search_conversation(query, limit)
            return _result(
                {
                    "ok": True,
                    "tool": self.name,
                    "action": "search",
                    "count": len(results),
                    "results": results,
                    "message": f"Conversation search returned {len(results)} result(s).",
                }
            )
        except ValueError as error:
            return _result(
                {
                    "ok": False,
                    "tool": self.name,
                    "action": "search",
                    "error_type": "invalid_argument",
                    "message": str(error),
                }
            )


class SearchApprovedLearningTool(BaseTool):
    def __init__(self, store_factory: Callable[[], LearningStore]):
        super().__init__(
            "search_approved_learning",
            (
                "Search only user-approved governed Memory or Skill entries. Use this to retrieve an "
                "approved reusable workflow when it is relevant. Pending and rejected candidates are never "
                "returned. 用于检索用户已批准的长期记忆、技能和可复用工作流程。"
            ),
            build_tool_metadata(
                Toolset.LEARNING,
                RiskLevel.LOW,
                AccessCategory.READ,
                allowed_modes=(RuntimeMode.CHAT, RuntimeMode.BACKGROUND),
            ),
        )
        self._store_factory = store_factory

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
                            "maxLength": config.LEARNING_SEARCH_MAX_QUERY_CHARS,
                        },
                        "kind": {
                            "type": "string",
                            "enum": ["all", "memory", "skill"],
                        },
                        "limit": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": config.LEARNING_SEARCH_MAX_RESULTS,
                        },
                    },
                    "required": ["query"],
                    "additionalProperties": False,
                },
            },
        }

    def execute(self, query=None, kind="all", limit=5, **kwargs):
        try:
            results = self._store_factory().search_approved(query, kind=kind, limit=limit)
            return _result(
                {
                    "ok": True,
                    "tool": self.name,
                    "action": "search",
                    "count": len(results),
                    "results": results,
                    "message": f"Approved learning search returned {len(results)} result(s).",
                }
            )
        except (LearningError, ValueError) as error:
            return _result(
                {
                    "ok": False,
                    "tool": self.name,
                    "action": "search",
                    "error_type": getattr(error, "error_type", "invalid_argument"),
                    "message": str(error),
                }
            )
