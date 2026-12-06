from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set


@dataclass(frozen=True)
class FrozenToolCall:
    call_id: str
    name: str
    raw_arguments: Any


@dataclass
class ToolLoopContinuation:
    context: List[Dict[str, Any]]
    discovery_mode: str
    exposed_tool_names: Set[str]
    max_tool_rounds: int
    runtime_mode: str
    trace_id: str
    confirmation_owner: Optional[str]
    total_tool_calls: int = 0
    executed_tools: List[Dict[str, Any]] = field(default_factory=list)
    next_round: int = 0
    pending_calls: List[FrozenToolCall] = field(default_factory=list)
    pending_call_index: int = 0
    post_tool_prompt_added: bool = False
    chat_started_at: Optional[float] = None


@dataclass(frozen=True)
class PendingToolConfirmation:
    confirmation_id: str
    owner_id: str
    tool_name: str
    tool_call_id: str
    frozen_kwargs: Dict[str, Any]
    created_at: float
    expires_at: float
    continuation: ToolLoopContinuation
    public_payload: Dict[str, Any]
    tool_instance: Any = None
    tool_metadata: Any = None


@dataclass(frozen=True)
class ConfirmationResolution:
    tool_call_id: str
    approved: bool
    frozen_kwargs: Dict[str, Any]
    error_type: Optional[str] = None
    tool_instance: Any = None
    tool_metadata: Any = None


class ConfirmationLookupError(ValueError):
    def __init__(self, error_type: str, message: str):
        super().__init__(message)
        self.error_type = error_type
