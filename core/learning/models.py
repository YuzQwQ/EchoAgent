from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any, Dict, List, Optional


class CandidateKind(str, Enum):
    MEMORY = "memory"
    SKILL = "skill"


class CandidateStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class LearningError(ValueError):
    def __init__(self, message: str, error_type: str = "learning_error"):
        super().__init__(message)
        self.error_type = error_type


@dataclass(frozen=True)
class LearningCandidate:
    id: str
    kind: str
    title: str
    content: str
    reason: str
    status: str
    created_at: str
    reviewed_at: Optional[str] = None
    review_note: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: Dict[str, Any]) -> "LearningCandidate":
        return cls(
            id=str(value.get("id", "")),
            kind=str(value.get("kind", "")),
            title=str(value.get("title", "")),
            content=str(value.get("content", "")),
            reason=str(value.get("reason", "")),
            status=str(value.get("status", "")),
            created_at=str(value.get("created_at", "")),
            reviewed_at=value.get("reviewed_at") or None,
            review_note=str(value.get("review_note", "")),
        )


@dataclass(frozen=True)
class ApprovedLearningContext:
    memory_messages: List[Dict[str, str]]
    skill_messages: List[Dict[str, str]]
    memory_ids: List[str]
    skill_ids: List[str]
    char_count: int
