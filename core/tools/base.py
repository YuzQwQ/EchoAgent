from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, Iterable, List, Optional

from config import config
from core.retrieval import clamp_limit, lexical_score, normalize_query


class Toolset(str, Enum):
    CORE = "core"
    LOCAL_FILES = "local-files"
    CLIPBOARD = "clipboard"
    WINDOWS = "windows"
    OBSERVER = "observer"
    VAULT = "vault"
    WEB = "web"
    LEARNING = "learning"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class AccessCategory(str, Enum):
    READ = "read"
    WRITE = "write"
    EXTERNAL = "external"
    CONTROL = "control"


class RuntimeMode(str, Enum):
    CHAT = "chat"
    OBSERVER = "observer"
    BACKGROUND = "background"


@dataclass(frozen=True)
class ToolMetadata:
    toolset: Toolset
    risk_level: RiskLevel
    access: frozenset[AccessCategory]
    allowed_modes: frozenset[RuntimeMode]
    requires_confirmation: bool = False
    discovery_terms: tuple[str, ...] = ()

    def __post_init__(self):
        if not isinstance(self.toolset, Toolset):
            raise TypeError("toolset must be a Toolset value")
        if not isinstance(self.risk_level, RiskLevel):
            raise TypeError("risk_level must be a RiskLevel value")
        if not self.access or any(not isinstance(item, AccessCategory) for item in self.access):
            raise ValueError("access must contain at least one AccessCategory value")
        if not self.allowed_modes or any(
            not isinstance(item, RuntimeMode) for item in self.allowed_modes
        ):
            raise ValueError("allowed_modes must contain at least one RuntimeMode value")
        if not isinstance(self.requires_confirmation, bool):
            raise TypeError("requires_confirmation must be a bool")
        if not isinstance(self.discovery_terms, tuple):
            raise TypeError("discovery_terms must be a tuple")
        if any(not isinstance(item, str) or not item.strip() for item in self.discovery_terms):
            raise ValueError("discovery_terms must contain non-empty strings")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "toolset": self.toolset.value,
            "risk_level": self.risk_level.value,
            "access": sorted(item.value for item in self.access),
            "allowed_modes": sorted(item.value for item in self.allowed_modes),
            "requires_confirmation": self.requires_confirmation,
            "discovery_terms": list(self.discovery_terms),
        }


def build_tool_metadata(
    toolset: Toolset,
    risk_level: RiskLevel,
    *access: AccessCategory,
    allowed_modes: Iterable[RuntimeMode] = (RuntimeMode.CHAT,),
    requires_confirmation: bool = False,
    discovery_terms: Iterable[str] = (),
) -> ToolMetadata:
    return ToolMetadata(
        toolset=toolset,
        risk_level=risk_level,
        access=frozenset(access),
        allowed_modes=frozenset(allowed_modes),
        requires_confirmation=requires_confirmation,
        discovery_terms=tuple(discovery_terms),
    )


class BaseTool(ABC):
    def __init__(self, name: str, description: str, metadata: ToolMetadata):
        if not isinstance(metadata, ToolMetadata):
            raise TypeError(f"Tool {name!r} requires complete ToolMetadata")
        self.name = name
        self.description = description
        self.metadata = metadata

    @abstractmethod
    def execute(self, **kwargs) -> Any:
        pass

    def to_dict(self) -> Dict[str, Any]:
        """Convert the tool to an OpenAI function schema."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "description": "Specific action to perform"},
                        "content": {
                            "type": "string",
                            "description": "Content for the action (e.g. text to write)",
                        },
                    },
                    "required": ["action"],
                },
            },
        }


class ToolRegistry:
    def __init__(self):
        self._tools: Dict[str, BaseTool] = {}

    def register(self, tool: BaseTool):
        if not isinstance(tool, BaseTool):
            raise TypeError("ToolRegistry only accepts BaseTool instances")
        if not isinstance(tool.metadata, ToolMetadata):
            raise TypeError(f"Tool {tool.name!r} requires complete ToolMetadata")
        self._tools[tool.name] = tool
        print(f"Tool Registered: {tool.name}")

    def get_tool(self, name: str) -> Optional[BaseTool]:
        return self._tools.get(name)

    def get_metadata(self, name: str) -> Optional[ToolMetadata]:
        tool = self.get_tool(name)
        return tool.metadata if tool else None

    def get_all_tools(self) -> List[BaseTool]:
        return list(self._tools.values())

    def get_catalog(self) -> List[Dict[str, Any]]:
        return [
            {"name": tool.name, **tool.metadata.to_dict()}
            for tool in self._tools.values()
        ]

    def search_catalog(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        normalized_query = normalize_query(query, config.TOOL_DISCOVERY_MAX_QUERY_CHARS)
        result_limit = clamp_limit(limit, 5, config.TOOL_DISCOVERY_MAX_RESULTS)
        matches = []
        for tool in self._tools.values():
            if tool.name == "search_tools" or getattr(tool, "exclude_from_search", False):
                continue
            metadata = tool.metadata.to_dict()
            score = lexical_score(
                normalized_query,
                (
                    (tool.name, 12),
                    (tool.description, 4),
                    (metadata["toolset"], 3),
                    (" ".join(metadata["access"]), 1),
                    (" ".join(metadata["discovery_terms"]), 5),
                ),
            )
            if score <= 0:
                continue
            matches.append(
                {
                    "name": tool.name,
                    "description": tool.description[:300],
                    "toolset": metadata["toolset"],
                    "risk_level": metadata["risk_level"],
                    "access": metadata["access"],
                    "requires_confirmation": metadata["requires_confirmation"],
                    "score": score,
                }
            )
        matches.sort(key=lambda item: (-item["score"], item["name"]))
        return matches[:result_limit]

    def get_capabilities_prompt(self) -> str:
        """Generate the capability summary injected into the system prompt."""
        if not self._tools:
            return ""

        prompt = "\n【当前系统已激活的能力模块 (System Capabilities)】\n"
        prompt += "你拥有以下扩展能力，请在回答相关问题时充分利用这些信息建立自我认知：\n"
        for tool in self._tools.values():
            prompt += f"- **{tool.name}**: {tool.description}\n"
        return prompt
